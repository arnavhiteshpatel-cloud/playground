# Measurement sensitivity and repeatability (empirical, development data)

Generated 2026-12-02 03:22 by `research/anatomy/tools/empirical_sensitivity.py` + `update_empirical.py`. Values are also written into `registry/measurements.yaml` (`expected_measurement_error`, `sensitivity.<dim>.observed`).

## Data and method

* **Renders**: validation harness dev split (Team 16) - Lee Perry-Smith head scan, identities base, id01, id02, id03 (smooth anatomical deformations), base view 50 mm-eq. at 0.8 m. Sweeps: yaw -60..60, pitch -30..30, roll -30..30 deg; dolly-zoom distance 0.25-3.0 m (face size constant); 12 light directions; downscaling to 16-200 px outer-canthal distance; synthetic occluders, blur, JPEG/WebP, noise/exposure. MediaPipe Face Landmarker detections: yaw_sweep 52/52, pitch_sweep 28/28, roll_sweep 28/28, distance_dolly 36/36, light_azimuth 28/28, light_elevation 20/20, resolution 72/72, occlusion 141/144, blur 80/80, compression 96/96, noise_exposure_colour 120/120.
* **Drift** = measurement on MediaPipe landmarks in the raw image (roll-aligned 2D frame; symmetry measures in the pose-normalised head frame) minus the same identity's frontal value; averaged over the 4 identities. *Projection-only* drift uses the exact GT 2D projections (geometry alone, no detector error).
* **Between-face SD** = SD across 34 synthetic StyleGAN2 faces (data/dev_faces) - a rough proxy for how much faces differ; it is inflated by their own pose/expression variation (many are smiling), so drift/SD ratios are optimistic for expression-sensitive measures. Observed level: drift/SD < 0.15 low, < 0.5 medium, otherwise high.
* **TTA SD** = SD over 12 random similarity transforms (+-3 deg, +-4 % scale, +-2 % shift) of the image re-run through MediaPipe (landmark repeatability, not accuracy).
* **Render bias** = MediaPipe frontal value minus the orthographic value of the GT landmarks (GT = MediaPipe's own frontal semantics transported onto the mesh; so this is mainly perspective at 0.8 m + detector error, not anatomical validity).
* Eyes are closed in the scan: eyelid/iris/pupil measurements are excluded from render checks (TTA only).
* Absolute (mm) measurements use the harness's known outer-canthal scale here (to isolate geometry); the engine's iris-based scale adds its own error (+-4.2 % prior; see 'Iris scale' below).

**These are development checks on one scan and synthetic faces - not validation results.** The independent validation team owns acceptance testing (held-out split).

## Table 1 - repeatability, render bias, yaw/pitch drift

| measurement | unit | between-face SD | TTA SD (synth, median) | TTA SD (render) | render bias | yaw drift /10deg | yaw /SD | pitch drift /10deg | pitch /SD |
|---|---|---|---|---|---|---|---|---|---|
| facial_index | index (x100) | 4.18 | 0.379 | 0.633 | 3.76 | 1.3 | 0.31 | 1.84 | 0.44 |
| fwhr | ratio | 0.123 | 0.00899 | 0.00646 | -0.124 | 0.0227 | 0.18 | 0.0649 | 0.53 |
| lower_face_proportion | ratio | 0.0236 | 0.00221 | 0.00347 | -0.00518 | 0.00888 | 0.38 | 0.0323 | 1.4 |
| thirds_mid_to_lower_ratio | ratio | 0.0864 | 0.00848 | 0.00651 | 0.0169 | 0.0195 | 0.23 | 0.0997 | 1.2 |
| upper_third_proportion | ratio | - | - | - | - | - | - | - | - |
| forehead_height_mm | mm | - | - | - | - | - | - | - | - |
| face_width_mm | mm | 7.45 | 1.02 | 0.279 | -5.09 | 2.25 | 0.3 | 0.39 | 0.052 |
| face_height_mm | mm | 6.22 | 0.827 | 0.951 | 0.833 | 1.2 | 0.19 | 2.62 | 0.42 |
| lower_face_height_mm | mm | 4.95 | 0.647 | 0.603 | -0.0773 | 0.902 | 0.18 | 4.08 | 0.82 |
| lower_third_lip_chin_ratio | ratio | 0.0477 | 0.00609 | 0.00742 | 0.00558 | 0.00836 | 0.18 | 0.00927 | 0.19 |
| forehead_width_ratio | ratio | 0.0253 | 0.00318 | 0.00535 | 0.0113 | 0.015 | 0.59 | 0.0144 | 0.57 |
| bitemporal_bizygomatic_ratio | ratio | 0.019 | 0.0023 | 0.00384 | 0.0157 | 0.0103 | 0.54 | 0.0116 | 0.61 |
| brow_to_lid_distance_ratio | ratio (of ex-ex) | 0.026 | 0.00226 | closed eyes | - | - | - | - | - |
| brow_slope_deg | deg | 3.27 | 0.284 | 0.274 | 0.0717 | 0.498 | 0.15 | 4.46 | 1.4 |
| brow_apex_position | fraction of eye width | 0.141 | 0.0119 | 0.00839 | 0.00898 | 0.0226 | 0.16 | 0.123 | 0.87 |
| brow_thickness_ratio | ratio (of ex-ex) | 0.00661 | 0.00102 | 0.00139 | 0.000994 | 0.00251 | 0.38 | 0.00202 | 0.31 |
| interbrow_distance_ratio | ratio | 0.0425 | 0.0103 | 0.00746 | 0.0175 | 0.0157 | 0.37 | 0.0123 | 0.29 |
| palpebral_fissure_length_mm | mm | 1.08 | 0.16 | 0.204 | -0.456 | 0.514 | 0.48 | 0.442 | 0.41 |
| palpebral_fissure_height_mm | mm | 1.46 | 0.124 | closed eyes | - | - | - | - | - |
| eye_aspect_ratio | ratio | 0.0602 | 0.00491 | closed eyes | - | - | - | - | - |
| canthal_tilt_deg | deg | 2.15 | 0.29 | 0.348 | -0.112 | 0.438 | 0.2 | 2.24 | 1 |
| intercanthal_width_mm | mm | 2.42 | 0.377 | 0.176 | -0.431 | 0.603 | 0.25 | 0.312 | 0.13 |
| biocular_width_mm | mm | 3.71 | 0.52 | 0.473 | -1.35 | 1.67 | 0.45 | 0.613 | 0.17 |
| interpupillary_distance_mm | mm | 3.32 | 0.499 | closed eyes | - | - | - | - | - |
| intercanthal_index | index (x100) | 1.86 | 0.339 | 0.215 | 0.088 | 0.324 | 0.17 | 0.629 | 0.34 |
| eye_separation_ratio | ratio | 0.0175 | 0.00248 | closed eyes | - | - | - | - | - |
| eye_width_to_intercanthal_ratio | ratio | 0.0642 | 0.0116 | 0.00754 | -0.003 | 0.0112 | 0.17 | 0.0211 | 0.33 |
| eye_to_face_width_ratio | ratio | 0.00959 | 0.00151 | 0.00164 | 0.00429 | 0.00295 | 0.31 | 0.00363 | 0.38 |
| inferior_scleral_show_ratio | ratio (of HVID) | 0.0617 | 0.00819 | closed eyes | - | - | - | - | - |
| midface_ratio | ratio | 0.105 | 0.00542 | closed eyes | - | - | - | - | - |
| eme_angle_deg | deg | 3.37 | 0.214 | closed eyes | - | - | - | - | - |
| face_width_level | fraction | 0.198 | 0.00422 | 0.00409 | -0.00861 | 0.000976 | 0.0049 | 0.112 | 0.57 |
| nasal_width_mm | mm | 3.2 | 0.35 | 0.272 | 0.41 | 0.634 | 0.2 | 0.564 | 0.18 |
| nasal_index | index (x100) | 7.91 | 0.82 | 1.25 | -0.728 | 1.46 | 0.18 | 7.68 | 0.97 |
| nose_width_to_intercanthal_ratio | ratio | 0.0655 | 0.0121 | 0.0107 | 0.0267 | 0.0145 | 0.22 | 0.0278 | 0.42 |
| nose_to_mouth_width_ratio | ratio | 0.067 | 0.00634 | 0.00958 | -0.00822 | 0.0198 | 0.3 | 0.00912 | 0.14 |
| nose_to_face_width_ratio | ratio | 0.0194 | 0.00256 | 0.00206 | 0.0132 | 0.00312 | 0.16 | 0.00452 | 0.23 |
| nasal_height_proportion | ratio | 0.0236 | 0.00221 | 0.00347 | 0.00518 | 0.00888 | 0.38 | 0.0323 | 1.4 |
| nasal_height_mm | mm | 3.08 | 0.481 | 0.586 | 0.91 | 1.1 | 0.36 | 3.11 | 1 |
| nasal_deviation_deg | deg | 1.54 | 0.305 | 0.285 | 2.52 | 0.141 | 0.092 | 0.525 | 0.34 |
| nasofrontal_angle_deg | deg | 2.18 | 0.268 | 0.382 | -15.5 | 1.43 | 0.66 | 1.46 | 0.67 |
| nasolabial_angle_deg | deg | 5.27 | 0.53 | 0.4 | -15.3 | 1.64 | 0.31 | 2.18 | 0.41 |
| nasal_tip_projection_ratio | ratio | 0.0216 | 0.00375 | 0.00577 | -0.0379 | 0.00979 | 0.45 | 0.0231 | 1.1 |
| mouth_width_mm | mm | 7.04 | 0.477 | 0.493 | 0.857 | 1.54 | 0.22 | 0.36 | 0.051 |
| upper_vermilion_height_mm | mm | 2.18 | 0.139 | 0.115 | -0.491 | 0.416 | 0.19 | 1.03 | 0.47 |
| lower_vermilion_height_mm | mm | 2.23 | 0.204 | 0.182 | 0.161 | 0.282 | 0.13 | 0.187 | 0.084 |
| lip_height_ratio | ratio | 0.0842 | 0.0114 | 0.0133 | -0.0695 | 0.053 | 0.63 | 0.119 | 1.4 |
| lip_fullness_ratio | ratio | 0.0756 | 0.00523 | 0.00819 | -0.0153 | 0.0295 | 0.39 | 0.0227 | 0.3 |
| cupids_bow_depth_ratio | ratio | 0.092 | 0.00519 | 0.0107 | 0.0446 | 0.0275 | 0.3 | 0.0754 | 0.82 |
| commissure_tilt_deg | deg | 5.76 | 0.344 | 0.434 | 0.508 | 0.458 | 0.079 | 4.45 | 0.77 |
| philtrum_length_mm | mm | 2.7 | 0.255 | 0.207 | 0.647 | 1.07 | 0.4 | 0.88 | 0.33 |
| philtrum_width_mm | mm | 2.09 | 0.162 | 0.146 | 0.0665 | 0.342 | 0.16 | 0.147 | 0.071 |
| philtrum_to_upper_vermilion_ratio | ratio | 0.992 | 0.0532 | 0.0891 | 0.361 | 0.2 | 0.2 | 0.469 | 0.47 |
| chin_philtrum_ratio | ratio | 0.464 | 0.0523 | 0.0599 | -0.135 | 0.13 | 0.28 | 0.084 | 0.18 |
| chin_height_mm | mm | 2.16 | 0.304 | 0.441 | -0.637 | 0.218 | 0.1 | 1.62 | 0.75 |
| chin_height_proportion | ratio | 0.0247 | 0.00214 | 0.00307 | -0.00901 | 0.00411 | 0.17 | 0.00321 | 0.13 |
| chin_width_ratio | ratio | 0.0145 | 0.00169 | 0.00147 | 0.00547 | 0.00259 | 0.18 | 0.00573 | 0.39 |
| chin_contour_angle_deg | deg | 4.27 | 0.424 | 0.353 | -2.55 | 0.443 | 0.1 | 5.29 | 1.2 |
| mentolabial_angle_deg | deg | 7.05 | 0.744 | 0.885 | 7.15 | 2.12 | 0.3 | 3.82 | 0.54 |
| bigonial_width_mm | mm | 6.74 | 0.905 | 0.244 | -4.31 | 1.45 | 0.22 | 1.9 | 0.28 |
| bigonial_bizygomatic_ratio | ratio | 0.019 | 0.00306 | 0.0027 | -0.00168 | 0.00427 | 0.23 | 0.0166 | 0.87 |
| jaw_contour_angle_frontal_deg | deg | 3.28 | 0.323 | 0.337 | -0.811 | 0.714 | 0.22 | 4 | 1.2 |
| gonial_angle_softtissue_deg | deg | 2.77 | 0.289 | 0.219 | -4.32 | 0.364 | 0.13 | 0.355 | 0.13 |
| gonion_vertical_position | fraction of lower face height | 0.0633 | 0.00402 | 0.00491 | -0.0331 | 0.00856 | 0.14 | 0.0901 | 1.4 |
| facial_convexity_angle_deg | deg | 2.84 | 0.204 | 0.205 | -3.65 | 0.191 | 0.067 | 1.94 | 0.68 |
| e_line_upper_lip_mm | mm | 1.51 | 0.128 | 0.216 | 1.47 | 0.261 | 0.17 | 0.168 | 0.11 |
| e_line_lower_lip_mm | mm | 1.25 | 0.142 | 0.189 | 0.874 | 0.298 | 0.24 | 0.369 | 0.29 |
| nasomental_angle_deg | deg | 2.43 | 0.405 | 0.539 | -8.74 | 0.521 | 0.21 | 2.88 | 1.2 |
| nasofacial_angle_deg | deg | 1.94 | 0.365 | 0.465 | 7.87 | 0.754 | 0.39 | 2.28 | 1.2 |
| facial_asymmetry_index | % of ex-ex | 0.621 | 0.0483 | 0.0647 | 0.000549 | 0.604 | 0.97 | 0.168 | 0.27 |
| eyes_region_asymmetry | % of ex-ex | 0.343 | 0.0599 | 0.113 | 0.467 | 0.572 | 1.7 | 0.109 | 0.32 |
| brows_region_asymmetry | % of ex-ex | 0.526 | 0.0798 | 0.105 | -0.0234 | 0.807 | 1.5 | 0.101 | 0.19 |
| nose_region_asymmetry | % of ex-ex | 0.666 | 0.0987 | 0.0544 | -0.64 | 0.217 | 0.33 | 0.074 | 0.11 |
| mouth_region_asymmetry | % of ex-ex | 0.375 | 0.0643 | 0.126 | 0.862 | 0.379 | 1 | 0.39 | 1 |
| jaw_region_asymmetry | % of ex-ex | 1.19 | 0.105 | 0.102 | -0.243 | 0.567 | 0.48 | 0.415 | 0.35 |
| cheeks_region_asymmetry | % of ex-ex | 0.609 | 0.0509 | 0.0649 | -0.0384 | 0.732 | 1.2 | 0.109 | 0.18 |
| eye_height_difference | % of ex-ex | 0.716 | 0.118 | 0.23 | -0.411 | 0.878 | 1.2 | 0.271 | 0.38 |
| brow_height_difference | % of ex-ex | 0.861 | 0.224 | 0.28 | 0.2 | 0.358 | 0.42 | 0.169 | 0.2 |
| mouth_corner_height_difference | % of ex-ex | 0.91 | 0.196 | 0.255 | 0.581 | 0.462 | 0.51 | 0.522 | 0.57 |
| nasal_tip_deviation | % of ex-ex | 1.55 | 0.178 | 0.234 | 2.01 | 0.0737 | 0.048 | 0.441 | 0.28 |
| chin_deviation | % of ex-ex | 2.29 | 0.244 | 0.367 | 0.37 | 3.49 | 1.5 | 0.379 | 0.17 |
| hemiface_width_asymmetry | % (normalised difference) | 2.62 | 0.269 | 0.245 | -4.83 | 1.63 | 0.62 | 0.899 | 0.34 |
| smile_width_ratio | ratio | 0.0849 | 0.00468 | 0.00635 | 0.0171 | 0.0102 | 0.12 | 0.00192 | 0.023 |

## Table 2 - perspective, lighting, resolution, occlusion (raw drift)

| measurement | 0.3 m vs 3 m | 0.5 m vs 3 m | 1.0 m vs 3 m | lighting max abs | res. 32 px | res. 24 px | hair fringe 0.8 | glasses | hand on cheek |
|---|---|---|---|---|---|---|---|---|---|
| facial_index | 9.95 | 5.5 | 1.96 | 4.08 | 0.441 | 1.15 | 0.605 | 2.17 | 2.13 |
| fwhr | -0.268 | -0.158 | -0.0758 | 0.0467 | 0.0231 | 0.0298 | 0.00834 | 0.0824 | 0.0512 |
| lower_face_proportion | -0.00717 | -0.00305 | -0.00163 | 0.0239 | 0.00193 | 0.0029 | 0.00919 | 0.00227 | 0.0119 |
| thirds_mid_to_lower_ratio | 0.0306 | 0.0171 | 0.0122 | 0.0567 | 0.0191 | 0.0216 | 0.025 | 0.0144 | 0.0437 |
| upper_third_proportion | - | - | - | - | - | - | - | - | - |
| forehead_height_mm | - | - | - | - | - | - | - | - | - |
| face_width_mm | -12.3 | -7.89 | -3.47 | 2.24 | 1.26 | 1.89 | 0.482 | 3 | 2.41 |
| face_height_mm | 2.21 | 0.583 | -0.244 | 5.08 | 0.749 | 0.493 | 0.672 | 0.282 | 0.891 |
| lower_face_height_mm | 0.517 | 0.0104 | -0.329 | 2.51 | 0.232 | 0.257 | 0.835 | 0.352 | 1.8 |
| lower_third_lip_chin_ratio | 0.0364 | 0.0201 | 0.00976 | 0.0433 | 0.00508 | 0.00485 | 0.00196 | 0.00911 | 0.0934 |
| forehead_width_ratio | 0.0243 | 0.0168 | 0.00472 | 0.0253 | 0.00906 | 0.00221 | 0.00174 | 0.0128 | 0.00393 |
| bitemporal_bizygomatic_ratio | 0.0164 | 0.0129 | 0.00384 | 0.0134 | 0.00769 | 0.00374 | 0.0037 | 0.00929 | 0.00511 |
| brow_slope_deg | -0.846 | -0.772 | -0.173 | 5.03 | 0.497 | 0.638 | 1.69 | 5.69 | 0.283 |
| brow_apex_position | 0.053 | -0.00832 | 0.0236 | 0.457 | 0.0103 | 0.00452 | 0.0609 | 0.438 | 0.0309 |
| brow_thickness_ratio | 0.00106 | 0.00049 | -0.000232 | 0.00656 | 0.00249 | 0.00439 | 0.00276 | 0.00355 | 0.000764 |
| interbrow_distance_ratio | 0.0653 | 0.0396 | 0.0177 | 0.0622 | 0.0123 | 0.02 | 0.0864 | 0.016 | 0.0288 |
| palpebral_fissure_length_mm | -0.757 | -0.992 | -0.529 | 2.32 | 1.41 | 1.72 | 0.242 | 2.61 | 0.471 |
| canthal_tilt_deg | -1.03 | -0.234 | -0.0141 | 2.14 | 0.442 | 0.291 | 0.567 | 3.64 | 1.59 |
| intercanthal_width_mm | -0.34 | -0.155 | -0.178 | 1.63 | 1.25 | 1.82 | 1.13 | 0.708 | 0.372 |
| biocular_width_mm | -1.93 | -2.15 | -1.23 | 4.02 | 1.53 | 1.59 | 0.689 | 4.48 | 0.855 |
| intercanthal_index | 0.455 | 0.771 | 0.334 | 2.53 | 2.15 | 2.84 | 0.997 | 2.75 | 0.545 |
| eye_width_to_intercanthal_ratio | -0.0146 | -0.0262 | -0.0117 | 0.0854 | 0.0717 | 0.0931 | 0.0347 | 0.0922 | 0.018 |
| eye_to_face_width_ratio | 0.0139 | 0.00465 | 0.00127 | 0.0165 | 0.0088 | 0.0102 | 0.00229 | 0.0155 | 0.00197 |
| face_width_level | -0.000909 | 0.00341 | -0.00333 | 0.0464 | 0.0141 | 0.0187 | 0.00872 | 0.0922 | 0.0948 |
| nasal_width_mm | 1.04 | 0.407 | 0.222 | 1.95 | 0.578 | 0.562 | 0.0914 | 1.77 | 2.98 |
| nasal_index | -0.66 | -0.115 | 0.366 | 5.14 | 1.02 | 1.67 | 2.44 | 3.86 | 5.62 |
| nose_width_to_intercanthal_ratio | 0.0429 | 0.0174 | 0.0125 | 0.0837 | 0.0574 | 0.0743 | 0.0348 | 0.0717 | 0.0897 |
| nose_to_mouth_width_ratio | -0.0244 | -0.022 | -0.00933 | 0.056 | 0.00668 | 0.0055 | 0.0105 | 0.0523 | 0.0746 |
| nose_to_face_width_ratio | 0.0344 | 0.0192 | 0.0085 | 0.0163 | 0.00178 | 0.00112 | 0.00074 | 0.00734 | 0.0263 |
| nasal_height_proportion | 0.00717 | 0.00305 | 0.00163 | 0.0239 | 0.00193 | 0.0029 | 0.00919 | 0.00227 | 0.0119 |
| nasal_height_mm | 1.69 | 0.573 | 0.0857 | 4.42 | 0.517 | 0.497 | 1.25 | 0.24 | 1.13 |
| nasal_deviation_deg | -0.831 | -0.222 | -0.286 | 2.72 | 0.146 | 0.557 | 0.185 | 2.02 | 0.757 |
| nasofrontal_angle_deg | 2.72 | 1.34 | 0.51 | 4.77 | 2.55 | 2.93 | 1.34 | 2.79 | 6.05 |
| nasolabial_angle_deg | 1.69 | 0.94 | 0.394 | 4.04 | 1.12 | 1.04 | 0.399 | 1.95 | 6.22 |
| nasal_tip_projection_ratio | -0.0179 | -0.00707 | -0.000398 | 0.03 | 0.00795 | 0.0141 | 0.00596 | 0.0224 | 0.0264 |
| mouth_width_mm | 2.37 | 1.51 | 0.683 | 1.93 | 0.87 | 0.851 | 0.442 | 0.49 | 6.64 |
| upper_vermilion_height_mm | -0.146 | -0.0225 | -0.215 | 1.22 | 0.322 | 0.435 | 0.0969 | 0.178 | 2.64 |
| lower_vermilion_height_mm | 0.734 | 0.536 | 0.0918 | 1.18 | 0.428 | 0.826 | 0.136 | 0.293 | 0.428 |
| lip_height_ratio | -0.0661 | -0.0399 | -0.0319 | 0.0985 | 0.0151 | 0.0158 | 0.0164 | 0.0398 | 0.262 |
| lip_fullness_ratio | -0.00514 | 4.64e-05 | -0.00884 | 0.059 | 0.0257 | 0.038 | 0.0065 | 0.00999 | 0.124 |
| cupids_bow_depth_ratio | 0.0384 | 0.0166 | 0.0213 | 0.0837 | 0.0403 | 0.0454 | 0.00915 | 0.0124 | 0.134 |
| commissure_tilt_deg | 2.19 | 1.7 | 0.885 | 2.34 | 0.568 | 0.723 | 0.634 | 0.696 | 3.44 |
| philtrum_length_mm | 1.46 | 0.665 | 0.427 | 1.5 | 0.542 | 0.413 | 0.306 | 0.272 | 0.611 |
| philtrum_width_mm | 0.526 | 0.305 | 0.161 | 0.601 | 0.161 | 0.292 | 0.117 | 0.107 | 1.5 |
| philtrum_to_upper_vermilion_ratio | 0.366 | 0.139 | 0.206 | 0.854 | 0.266 | 0.294 | 0.114 | 0.142 | 0.989 |
| chin_philtrum_ratio | -0.311 | -0.177 | -0.11 | 0.256 | 0.0634 | 0.0408 | 0.0132 | 0.0281 | 0.226 |
| chin_height_mm | -0.948 | -0.711 | -0.408 | 1.6 | 0.175 | 0.385 | 0.426 | 0.212 | 1.65 |
| chin_height_proportion | -0.0173 | -0.0107 | -0.00401 | 0.0239 | 0.00123 | 0.0044 | 0.00172 | 0.00192 | 0.0159 |
| chin_width_ratio | 0.0278 | 0.0166 | 0.00717 | 0.015 | 0.00671 | 0.00617 | 0.0187 | 0.00174 | 0.0211 |
| chin_contour_angle_deg | -3.93 | -2.12 | -0.548 | 4.37 | 0.273 | 0.392 | 2.19 | 0.962 | 4.87 |
| mentolabial_angle_deg | 3.33 | 1.31 | 0.724 | 5.7 | 0.427 | 0.981 | 3.04 | 3.51 | 4.45 |
| bigonial_width_mm | -7.87 | -5.13 | -2.49 | 3.36 | 2.29 | 2.67 | 1.52 | 3.09 | 7.09 |
| bigonial_bizygomatic_ratio | 0.0162 | 0.00936 | 0.00224 | 0.0343 | 0.00979 | 0.00892 | 0.00972 | 0.00534 | 0.0385 |
| jaw_contour_angle_frontal_deg | 3.19 | 1.36 | 0.737 | 2.68 | 0.2 | 0.103 | 0.793 | 2.02 | 5.58 |
| gonial_angle_softtissue_deg | 2.51 | 1.34 | 0.305 | 2.54 | 0.235 | 0.26 | 2.34 | 0.958 | 2.72 |
| gonion_vertical_position | -0.0643 | -0.0333 | -0.0155 | 0.0619 | 0.0162 | 0.0105 | 0.0169 | 0.0484 | 0.0322 |
| facial_convexity_angle_deg | -0.521 | -0.295 | -0.0145 | 1.88 | 0.199 | 0.124 | 1 | 0.923 | 0.491 |
| e_line_upper_lip_mm | 0.623 | 0.355 | 0.221 | 0.986 | 0.378 | 0.229 | 0.549 | 0.326 | 0.925 |
| e_line_lower_lip_mm | 0.733 | 0.502 | 0.133 | 1.1 | 0.237 | 0.594 | 0.501 | 0.92 | 1.36 |
| nasomental_angle_deg | 1.43 | 0.552 | 0.133 | 2.55 | 1.01 | 1.61 | 0.295 | 0.86 | 2.91 |
| nasofacial_angle_deg | -1.18 | -0.406 | -0.0545 | 3.06 | 1.08 | 1.57 | 0.261 | 1.49 | 3.17 |
| facial_asymmetry_index | -0.0577 | 0.00904 | 0.0628 | 0.371 | 0.0353 | 0.0364 | 0.0812 | 0.077 | 0.253 |
| eyes_region_asymmetry | -0.104 | -0.0315 | 0.0129 | 1.08 | 0.0421 | 0.116 | 0.28 | 0.155 | 0.476 |
| brows_region_asymmetry | -0.351 | -0.204 | -0.013 | 0.587 | 0.29 | 0.455 | 0.245 | 0.767 | 0.245 |
| nose_region_asymmetry | 0.02 | -0.00153 | -0.0499 | 0.805 | 0.0294 | 0.0725 | 0.0526 | 0.426 | 0.389 |
| mouth_region_asymmetry | 0.0224 | 0.124 | 0.207 | 0.747 | 0.0667 | 0.0852 | 0.147 | 0.568 | 0.611 |
| jaw_region_asymmetry | -0.0677 | 0.185 | 0.171 | 0.862 | 0.19 | 0.095 | 0.0841 | 0.751 | 0.801 |
| cheeks_region_asymmetry | -0.0152 | -0.00432 | -9.64e-05 | 0.407 | 0.0893 | 0.0364 | 0.139 | 0.288 | 0.627 |
| eye_height_difference | -0.0817 | -0.00562 | -0.115 | 2 | 0.218 | 0.356 | 0.732 | 0.603 | 0.504 |
| brow_height_difference | 0.831 | 0.242 | 0.118 | 1.96 | 0.845 | 1.09 | 0.52 | 0.82 | 1.28 |
| mouth_corner_height_difference | 0.119 | 0.263 | 0.379 | 2.5 | 0.35 | 0.293 | 0.53 | 0.19 | 1.38 |
| nasal_tip_deviation | -0.505 | 0.0366 | -0.133 | 1.16 | 0.0748 | 0.126 | 0.34 | 1.66 | 0.625 |
| chin_deviation | 0.186 | -0.392 | -0.138 | 1.52 | 0.233 | 0.636 | 0.459 | 1.12 | 1.79 |
| hemiface_width_asymmetry | 0.608 | 0.162 | 0.0884 | 1.71 | 0.195 | 0.274 | 0.149 | 2.13 | 1.67 |
| smile_width_ratio | 0.0381 | 0.0293 | 0.0145 | 0.0445 | 0.00663 | 0.00175 | 0.00884 | 0.0321 | 0.0813 |

## Highlights (read with the tables)

See `research/anatomy/REPORT.md` section 6 for the interpretation; key observations are summarised there and in the registry
`notes`. The numbers above are regenerated by the tools; prose in REPORT.md quotes them as of the generation date.
