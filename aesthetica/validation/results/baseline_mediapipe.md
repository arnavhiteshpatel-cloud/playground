# Baseline: raw MediaPipe Face Landmarker vs synthetic ground truth (Team 16)

Generated 2026-12-02 03:13 by `validation/scripts/baseline_mediapipe.py`. MediaPipe Tasks 1.2.3, model `models/face_landmarker.task` sha256 `64184e229b263107...`, IMAGE mode, num_faces=2, default confidences 0.5. Items: dev: 980, heldout: 865.

These are the **raw, uncorrected** numbers that any engine correction (pose/perspective normalisation, quality gating, fusion) must beat on the held-out split. All numbers below were computed by the script; medians are over identities (dev: 4, held-out: 5) and, for degradations, over source views.

## Definitions

- **GT landmarks**: MediaPipe's own frontal near-orthographic placement back-projected onto the mesh (see `validation/harness/gt_landmarks.py`); this measures consistency/robustness, not anatomical truth.
- **NME** = mean 2D error / scale_px x 100, scale_px = frontal-equivalent outer-canthal distance in px (f x |P33-P263| / depth; pose-independent, no open eyes needed). 1 % NME ~ 0.88 mm on this face.
- **core visible** = landmarks with stable GT definition (3D scatter < 1.5 mm, not depth-ambiguous, not on the frontal occluding contour, not eyelid/iris) AND clearly visible (vis_class 2) in the image.
- **Ratio drift** = 100 x (ratio measured in the image / ratio of the GT frontal-orthographic landmarks - 1). `raw` uses MediaPipe landmarks; `GT proj.` uses the exact projected GT landmarks (pure geometry, no detector error).
- Ratios: `face_width_height` = |zygion_r-zygion_l| / |forehead_top-menton|; `nose_width_mouth_width` = |alar_r-alar_l| / |cheilion_r-cheilion_l|; `midface_lowerface` = |glabella-subnasale| / |subnasale-menton|; `jaw_width_face_width` = |gonion_r-gonion_l| / |zygion_r-zygion_l|; `mouth_width_face_width` = |cheilion_r-cheilion_l| / |zygion_r-zygion_l|; `intercanthal_biocular` = |endocanthion_r-endocanthion_l| / |exocanthion_r-exocanthion_l|; `nose_length_face_height` = |nasion-subnasale| / |forehead_top-menton|; `chin_height_lowerface` = |labrale_inferius-menton| / |subnasale-menton|; `biocular_face_width` = |exocanthion_r-exocanthion_l| / |zygion_r-zygion_l|.

## Key numbers

| condition | NME core (%) | det. rate | face_width_height raw / GT-proj (%) | nose_width_mouth_width raw / GT-proj (%) | midface_lowerface raw / GT-proj (%) | jaw_width_face_width raw / GT-proj (%) |
|---|---|---|---|---|---|---|
| dev_yaw-30 | 2.39 | 1.00 | -13.55 / -16.07 | 6.07 / 4.50 | 2.73 / 0.99 | -3.47 / 2.40 |
| dev_yaw30 | 1.55 | 1.00 | -11.78 / -21.30 | -0.76 / -3.86 | 8.01 / 1.32 | -2.19 / -0.21 |
| dev_yaw-60 | 7.37 | 1.00 | -28.12 / -47.42 | -5.71 / 11.81 | 14.38 / 0.19 | -5.28 / 2.39 |
| dev_yaw60 | 4.79 | 1.00 | -30.55 / -57.07 | 23.36 / -15.62 | 17.81 / 0.55 | -5.09 / -5.45 |
| dev_yaw0 | 0.97 | 1.00 | -4.43 / -6.97 | 0.04 / 0.76 | 1.87 / 1.50 | 0.20 / 1.94 |
| heldout_yaw-25 | 1.87 | 1.00 | -10.77 / -13.85 | 4.44 / 5.14 | 4.24 / 1.08 | -1.78 / 4.29 |
| heldout_yaw25 | 1.37 | 1.00 | -10.51 / -16.33 | 0.48 / -4.14 | 1.69 / 1.32 | -1.12 / -1.76 |
| heldout_yaw-35 | 3.03 | 1.00 | -16.41 / -20.90 | 17.10 / 7.23 | 8.55 / 0.81 | -5.87 / 5.34 |
| heldout_yaw35 | 2.01 | 1.00 | -14.99 / -24.57 | -0.41 / -6.87 | 8.64 / 1.11 | -2.21 / -3.75 |
| heldout_yaw-55 | 6.32 | 1.00 | -26.66 / -42.55 | -0.87 / 13.97 | 12.17 / 0.46 | -1.37 / 8.64 |
| heldout_yaw55 | 4.46 | 1.00 | -21.61 / -48.22 | 18.71 / -16.26 | 14.95 / 0.73 | -5.13 / -9.91 |
| dev_pitch-30 | 2.57 | 1.00 | 13.46 / 8.98 | -6.07 / -1.02 | -22.54 / -21.40 | 2.44 / 5.43 |
| dev_pitch30 | 2.35 | 1.00 | 6.88 / 13.06 | 3.75 / 2.50 | 49.31 / 31.05 | -7.56 / -1.61 |
| dev_distance_dolly_0.25 | 2.28 | 1.00 | -12.34 / -18.38 | -2.60 / 2.32 | 5.45 / 4.67 | 2.89 / 5.29 |
| dev_distance_dolly_0.3 | 1.87 | 1.00 | -11.31 / -16.00 | -1.78 / 1.95 | 4.32 / 3.92 | 2.24 / 4.57 |
| dev_distance_dolly_1.5 | 1.13 | 1.00 | -2.53 / -3.90 | 0.52 / 0.41 | 1.88 / 0.80 | 0.15 / 1.07 |
| dev_distance_dolly_3.0 | 0.90 | 1.00 | -1.78 / -2.00 | 0.37 / 0.21 | 1.79 / 0.40 | -0.13 / 0.55 |
| dev_distance_fixed_26mm_0.25 | 2.06 | 1.00 | -12.89 / -18.38 | 3.25 / 2.32 | 4.31 / 4.67 | 2.11 / 5.29 |
| dev_distance_fixed_26mm_0.3 | 1.63 | 1.00 | -12.86 / -16.00 | 3.57 / 1.95 | 2.93 / 3.92 | 1.06 / 4.57 |
| dev_distance_fixed_26mm_1.5 | n/a | 0.00 | n/a / -3.90 | n/a / 0.41 | n/a / 0.80 | n/a / 1.07 |
| dev_distance_fixed_26mm_3.0 | n/a | 0.00 | n/a / -2.00 | n/a / 0.21 | n/a / 0.40 | n/a / 0.55 |
| heldout_distance_dolly_0.28 | 2.19 | 1.00 | -11.79 / -17.79 | 0.64 / 2.22 | 5.86 / 4.12 | 2.61 / 4.37 |
| heldout_distance_dolly_0.35 | 1.83 | 1.00 | -9.77 / -14.94 | 1.59 / 1.80 | 2.38 / 3.32 | 2.04 / 3.64 |
| heldout_distance_dolly_1.2 | 1.03 | 1.00 | -3.13 / -5.07 | 2.05 / 0.54 | 1.79 / 0.99 | -0.32 / 1.20 |
| heldout_distance_dolly_1.8 | 1.00 | 1.00 | -2.69 / -3.46 | -0.40 / 0.36 | 1.49 / 0.66 | -0.57 / 0.82 |

Frontal reference condition (yaw = 0 renders of the yaw sweep, 50 mm-eq at 0.8 m, all identities of both splits; includes the perspective of 0.8 m, so it is NOT a zero-drift floor): face_width_height: median -4.61 %, max |.| 6.59 %; nose_width_mouth_width: median +0.05 %, max |.| 2.83 %; midface_lowerface: median +1.90 %, max |.| 3.04 %; jaw_width_face_width: median +0.26 %, max |.| 1.67 %; mouth_width_face_width: median +6.27 %, max |.| 7.54 %; intercanthal_biocular: median +0.58 %, max |.| 1.84 %; nose_length_face_height: median +1.51 %, max |.| 3.45 %; chin_height_lowerface: median -1.40 %, max |.| 1.67 %; biocular_face_width: median +2.83 %, max |.| 4.46 %

## Small faces: full-frame detection vs relative face size

Over 235 items of the far/wide experiments (rear-camera far, mirror selfie, fixed-26 mm distance, focal sweep): full-frame detection rate 0.45; the largest missed face oval spanned 0.117 of the longer image side and the smallest detected 0.104 (detection rate 0.0 for face fraction < 0.10, 1.0 for >= 0.12). With an ORACLE crop around the GT face (half-size 2x face size) detection is 1.00 with median core NME 1.45 %. => Failures are caused by the detector's relative-size limit (short-range BlazeFace), not by too few face pixels; the engine needs a small-face detection path (crop/tile/full-range detector).

## Identity discriminability (known deformations)

% change vs base identity for ratios whose TRUE change (deformation applied to the base GT points) is >= 2 %: true / MediaPipe canonical frontal-ortho / raw MediaPipe on the frontal 0.8 m render.

| identity | split | ratio | true | MP canonical | MP raw frontal |
|---|---|---|---|---|---|
| id01 | dev | nose_width_mouth_width | -5.29 | -4.14 | -4.99 |
| id01 | dev | jaw_width_face_width | +7.81 | +1.40 | +3.17 |
| id01 | dev | mouth_width_face_width | +5.59 | +5.96 | +6.60 |
| id02 | dev | midface_lowerface | +4.21 | +3.31 | +3.51 |
| id02 | dev | nose_length_face_height | +4.96 | +1.83 | +1.27 |
| id04 | heldout | face_width_height | -6.86 | -4.14 | -5.35 |
| id04 | heldout | midface_lowerface | -4.51 | -0.76 | -0.38 |
| id04 | heldout | jaw_width_face_width | -2.25 | -0.80 | -1.88 |
| id05 | heldout | face_width_height | +4.04 | +3.70 | +3.85 |
| id05 | heldout | midface_lowerface | +2.24 | +2.16 | +1.82 |
| id06 | heldout | face_width_height | +2.27 | +2.34 | +2.25 |
| id06 | heldout | jaw_width_face_width | -2.81 | -0.87 | -1.26 |
| id06 | heldout | mouth_width_face_width | -2.12 | -1.01 | -1.37 |
| id07 | heldout | face_width_height | -2.48 | -2.39 | -1.79 |
| id07 | heldout | nose_width_mouth_width | -3.38 | -2.27 | -2.99 |
| id07 | heldout | midface_lowerface | -5.36 | -3.49 | -2.23 |
| id07 | heldout | jaw_width_face_width | +4.88 | +0.74 | +1.72 |
| id07 | heldout | mouth_width_face_width | +3.49 | +2.54 | +3.96 |
| id07 | heldout | nose_length_face_height | -2.32 | -1.81 | -0.48 |
| id08 | heldout | face_width_height | -4.00 | -1.89 | -3.93 |
| id08 | heldout | midface_lowerface | +2.87 | +1.88 | +2.30 |
| id08 | heldout | jaw_width_face_width | +2.31 | -0.02 | +0.84 |
| id08 | heldout | nose_length_face_height | +2.63 | +1.26 | +1.50 |

MediaPipe's face-oval (jaw/zygion) landmarks respond only partially to true jaw/face-width changes (see rows for jaw_width_face_width): width measurements from these landmarks under-report real between-person differences even in ideal frontal views.

## Interpretation notes

- `face_width_height` (zygion 234/454) and `jaw_width_face_width` (gonion 172/397) use face-oval landmarks that MediaPipe places on the *apparent* (occluding) contour, while the GT keeps a fixed 3D surface point (flagged depth-ambiguous/silhouette in the GT definition). Their GT-projection drift is therefore definition-sensitive (e.g. dev vs held-out GT-projection curves differ for the jaw), and raw MediaPipe drifts less than the fixed-point projection. Ratios built from interior landmarks (nose, mouth, midline) are cleaner tests of perspective/pose correction.
- Pose and dolly-distance sweeps had 100 % detection; detection failures in this baseline come from small relative face size, side crops and the mirror/rear-far scenarios (see above).

## Full table (per split / experiment / condition)

| split | experiment | condition | n | det | loc | NME core med | p90 | NME contour | NME self-occl. | NME occluder | drift face_width_height raw | drift nose_width_mouth_width raw | drift midface_lowerface raw | drift jaw_width_face_width raw |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev | blur | frontal/defocus3 | 4 | 1.00 | 1.00 | 1.19 | 1.25 | 1.96 | 1.52 | n/a | -4.71 | 1.81 | 1.55 | -0.03 |
| dev | blur | frontal/defocus8 | 4 | 1.00 | 1.00 | 1.62 | 1.80 | 2.78 | 1.88 | n/a | -6.06 | 3.47 | 2.24 | -1.21 |
| dev | blur | frontal/gauss0.5 | 4 | 1.00 | 1.00 | 0.97 | 1.06 | 1.60 | 1.17 | n/a | -4.52 | -0.10 | 1.92 | 0.17 |
| dev | blur | frontal/gauss1 | 4 | 1.00 | 1.00 | 1.02 | 1.12 | 1.67 | 1.31 | n/a | -4.66 | 0.24 | 1.63 | 0.12 |
| dev | blur | frontal/gauss2 | 4 | 1.00 | 1.00 | 1.22 | 1.28 | 2.12 | 1.69 | n/a | -4.84 | 1.50 | 1.67 | -0.12 |
| dev | blur | frontal/gauss4 | 4 | 1.00 | 1.00 | 1.50 | 1.59 | 2.78 | 2.28 | n/a | -5.98 | 2.29 | 2.08 | -0.91 |
| dev | blur | frontal/gauss8 | 4 | 1.00 | 1.00 | 2.97 | 3.10 | 4.24 | 2.84 | n/a | -6.61 | -0.32 | 4.53 | -1.65 |
| dev | blur | frontal/motion12_d | 4 | 1.00 | 1.00 | 1.43 | 1.50 | 2.29 | 1.90 | n/a | -5.34 | 2.50 | 2.14 | -0.14 |
| dev | blur | frontal/motion25_v | 4 | 1.00 | 1.00 | 2.10 | 2.34 | 3.48 | 2.01 | n/a | -7.33 | 0.37 | 4.41 | -1.39 |
| dev | blur | frontal/motion6_h | 4 | 1.00 | 1.00 | 1.06 | 1.10 | 1.87 | 1.03 | n/a | -4.21 | 1.16 | 1.48 | 0.36 |
| dev | blur | selfie/defocus3 | 4 | 1.00 | 1.00 | 1.94 | 2.01 | 3.11 | 4.14 | n/a | -10.71 | 5.95 | 8.54 | -0.99 |
| dev | blur | selfie/defocus8 | 4 | 1.00 | 1.00 | 1.75 | 1.83 | 2.70 | 3.82 | n/a | -10.26 | 4.20 | 10.41 | -3.45 |
| dev | blur | selfie/gauss0.5 | 4 | 1.00 | 1.00 | 1.78 | 1.82 | 2.32 | 3.98 | n/a | -10.24 | 2.60 | 9.19 | -0.38 |
| dev | blur | selfie/gauss1 | 4 | 1.00 | 1.00 | 1.77 | 1.82 | 2.48 | 3.95 | n/a | -10.41 | 3.14 | 8.83 | -0.50 |
| dev | blur | selfie/gauss2 | 4 | 1.00 | 1.00 | 1.88 | 1.94 | 3.04 | 4.19 | n/a | -10.62 | 5.91 | 8.52 | -1.17 |
| dev | blur | selfie/gauss4 | 4 | 1.00 | 1.00 | 1.71 | 1.76 | 2.93 | 3.97 | n/a | -10.48 | 4.01 | 10.10 | -2.50 |
| dev | blur | selfie/gauss8 | 4 | 1.00 | 1.00 | 2.22 | 2.25 | 5.50 | 2.76 | n/a | -8.94 | 0.46 | 12.87 | -3.99 |
| dev | blur | selfie/motion12_d | 4 | 1.00 | 1.00 | 1.83 | 1.90 | 3.01 | 4.20 | n/a | -11.01 | 5.63 | 9.46 | -0.93 |
| dev | blur | selfie/motion25_v | 4 | 1.00 | 1.00 | 2.93 | 3.05 | 7.21 | 3.01 | n/a | -13.19 | -0.58 | 16.10 | -2.89 |
| dev | blur | selfie/motion6_h | 4 | 1.00 | 1.00 | 1.65 | 1.74 | 2.55 | 3.98 | n/a | -10.00 | 3.85 | 8.49 | -0.76 |
| dev | camera_height | cam_pitch=-15 | 4 | 1.00 | 1.00 | 1.47 | 1.49 | 3.70 | 2.39 | n/a | -3.82 | 0.28 | 20.16 | -2.15 |
| dev | camera_height | cam_pitch=-25 | 4 | 1.00 | 1.00 | 1.94 | 2.06 | 5.13 | 2.46 | n/a | 2.61 | 3.63 | 36.78 | -5.60 |
| dev | camera_height | cam_pitch=-5 | 4 | 1.00 | 1.00 | 1.38 | 1.42 | 1.91 | 3.17 | n/a | -6.62 | 1.17 | 6.90 | -1.47 |
| dev | camera_height | cam_pitch=15 | 4 | 1.00 | 1.00 | 1.58 | 1.68 | 2.95 | 10.34 | n/a | -0.37 | -2.43 | -11.17 | 0.44 |
| dev | camera_height | cam_pitch=5 | 4 | 1.00 | 1.00 | 1.07 | 1.18 | 1.75 | 1.78 | n/a | -4.42 | -1.18 | -2.38 | 1.00 |
| dev | compression | frontal/messenger_twice | 4 | 1.00 | 1.00 | 0.98 | 1.13 | 1.56 | 1.15 | n/a | -4.63 | -0.07 | 1.99 | 0.23 |
| dev | compression | frontal/q15 | 4 | 1.00 | 1.00 | 1.01 | 1.11 | 1.50 | 1.80 | n/a | -5.54 | 1.56 | 3.01 | 1.27 |
| dev | compression | frontal/q25 | 4 | 1.00 | 1.00 | 1.05 | 1.07 | 1.56 | 1.26 | n/a | -4.92 | -0.28 | 1.65 | 0.80 |
| dev | compression | frontal/q40 | 4 | 1.00 | 1.00 | 1.00 | 1.10 | 1.66 | 1.25 | n/a | -4.31 | -0.06 | 1.17 | 1.01 |
| dev | compression | frontal/q60 | 4 | 1.00 | 1.00 | 0.92 | 1.07 | 1.47 | 1.12 | n/a | -4.89 | 0.68 | 1.71 | 0.63 |
| dev | compression | frontal/q8 | 4 | 1.00 | 1.00 | 1.37 | 1.43 | 2.11 | 2.49 | n/a | -4.29 | 0.26 | -2.79 | 1.11 |
| dev | compression | frontal/q80 | 4 | 1.00 | 1.00 | 1.00 | 1.05 | 1.60 | 1.26 | n/a | -4.48 | -0.26 | 1.89 | 0.15 |
| dev | compression | frontal/q95 | 4 | 1.00 | 1.00 | 0.93 | 1.05 | 1.58 | 1.32 | n/a | -4.60 | 0.05 | 1.82 | 0.29 |
| dev | compression | frontal/screenshot_of_jpeg | 4 | 1.00 | 1.00 | 1.07 | 1.17 | 1.66 | 1.21 | n/a | -4.74 | -0.27 | 2.13 | 0.30 |
| dev | compression | frontal/small_q30 | 4 | 1.00 | 1.00 | 2.61 | 2.79 | 3.43 | 2.39 | n/a | -6.91 | -1.67 | 3.45 | -0.67 |
| dev | compression | frontal/social_media | 4 | 1.00 | 1.00 | 0.98 | 1.08 | 1.47 | 1.07 | n/a | -4.93 | 0.40 | 1.37 | 0.49 |
| dev | compression | frontal/webp50 | 4 | 1.00 | 1.00 | 0.99 | 1.05 | 1.73 | 1.45 | n/a | -4.34 | -2.29 | 1.90 | 0.22 |
| dev | compression | selfie/messenger_twice | 4 | 1.00 | 1.00 | 1.71 | 1.74 | 2.14 | 3.93 | n/a | -10.16 | 2.38 | 10.19 | -0.37 |
| dev | compression | selfie/q15 | 4 | 1.00 | 1.00 | 1.46 | 1.57 | 2.10 | 4.05 | n/a | -10.12 | 3.70 | 11.78 | -0.74 |
| dev | compression | selfie/q25 | 4 | 1.00 | 1.00 | 1.73 | 1.75 | 2.33 | 4.00 | n/a | -10.76 | 2.17 | 10.33 | -0.55 |
| dev | compression | selfie/q40 | 4 | 1.00 | 1.00 | 1.66 | 1.72 | 2.20 | 3.92 | n/a | -10.29 | 3.67 | 10.15 | -0.36 |
| dev | compression | selfie/q60 | 4 | 1.00 | 1.00 | 1.83 | 1.87 | 2.37 | 3.95 | n/a | -10.06 | 2.41 | 10.26 | -0.22 |
| dev | compression | selfie/q8 | 4 | 1.00 | 1.00 | 1.88 | 2.02 | 2.21 | 3.96 | n/a | -9.10 | 1.11 | 8.39 | -1.38 |
| dev | compression | selfie/q80 | 4 | 1.00 | 1.00 | 1.75 | 1.76 | 2.19 | 3.92 | n/a | -10.18 | 1.99 | 9.82 | -0.41 |
| dev | compression | selfie/q95 | 4 | 1.00 | 1.00 | 1.74 | 1.79 | 2.26 | 4.02 | n/a | -10.28 | 2.30 | 9.63 | -0.37 |
| dev | compression | selfie/screenshot_of_jpeg | 4 | 1.00 | 1.00 | 1.76 | 1.80 | 2.36 | 4.02 | n/a | -10.18 | 3.42 | 10.19 | -0.48 |
| dev | compression | selfie/small_q30 | 4 | 1.00 | 1.00 | 2.28 | 2.45 | 2.89 | 2.77 | n/a | -10.03 | 2.72 | 9.69 | -1.73 |
| dev | compression | selfie/social_media | 4 | 1.00 | 1.00 | 1.69 | 1.78 | 2.47 | 3.89 | n/a | -10.31 | 3.29 | 9.46 | -0.49 |
| dev | compression | selfie/webp50 | 4 | 1.00 | 1.00 | 1.64 | 1.73 | 2.56 | 3.87 | n/a | -10.31 | 1.09 | 8.60 | -0.63 |
| dev | crop_equivalence | tele_direct | 4 | 1.00 | 1.00 | 1.13 | 1.19 | 1.86 | 1.67 | n/a | -6.77 | 0.55 | 2.41 | 0.69 |
| dev | crop_equivalence | wide_full | 4 | 1.00 | 1.00 | 1.49 | 1.58 | 2.16 | 1.76 | n/a | -8.44 | 0.00 | 2.15 | 0.51 |
| dev | crop_equivalence | wide_hires | 4 | 1.00 | 1.00 | 1.13 | 1.19 | 1.86 | 1.67 | n/a | -6.77 | 0.55 | 2.41 | 0.69 |
| dev | distance_dolly | dist=0.25 | 4 | 1.00 | 1.00 | 2.28 | 2.29 | 6.07 | 2.43 | n/a | -12.34 | -2.60 | 5.45 | 2.89 |
| dev | distance_dolly | dist=0.3 | 4 | 1.00 | 1.00 | 1.87 | 1.98 | 4.74 | 2.66 | n/a | -11.31 | -1.78 | 4.32 | 2.24 |
| dev | distance_dolly | dist=0.4 | 4 | 1.00 | 1.00 | 1.58 | 1.88 | 2.82 | 2.94 | n/a | -9.52 | -0.36 | 3.05 | 1.72 |
| dev | distance_dolly | dist=0.5 | 4 | 1.00 | 1.00 | 1.51 | 1.79 | 2.57 | 2.04 | n/a | -7.49 | -1.34 | 3.26 | 1.24 |
| dev | distance_dolly | dist=0.7 | 4 | 1.00 | 1.00 | 1.45 | 1.50 | 2.15 | 1.24 | n/a | -5.70 | -0.76 | 2.62 | 0.88 |
| dev | distance_dolly | dist=1.0 | 4 | 1.00 | 1.00 | 1.22 | 1.23 | 1.83 | 0.29 | n/a | -4.09 | -0.13 | 2.99 | 0.02 |
| dev | distance_dolly | dist=1.5 | 4 | 1.00 | 1.00 | 1.13 | 1.19 | 1.78 | 1.63 | n/a | -2.53 | 0.52 | 1.88 | 0.15 |
| dev | distance_dolly | dist=2.0 | 4 | 1.00 | 1.00 | 0.94 | 1.01 | 1.57 | 2.29 | n/a | -2.67 | -0.48 | 2.62 | 0.02 |
| dev | distance_dolly | dist=3.0 | 4 | 1.00 | 1.00 | 0.90 | 0.95 | 1.35 | 1.42 | n/a | -1.78 | 0.37 | 1.79 | -0.13 |
| dev | distance_fixed_26mm | dist=0.25 | 4 | 1.00 | 1.00 | 2.06 | 2.11 | 5.88 | 2.78 | n/a | -12.89 | 3.25 | 4.31 | 2.11 |
| dev | distance_fixed_26mm | dist=0.3 | 4 | 1.00 | 1.00 | 1.63 | 1.74 | 3.58 | 2.84 | n/a | -12.86 | 3.57 | 2.93 | 1.06 |
| dev | distance_fixed_26mm | dist=0.35 | 4 | 1.00 | 1.00 | 1.64 | 1.68 | 3.86 | 2.90 | n/a | -10.90 | 3.62 | 2.68 | 1.43 |
| dev | distance_fixed_26mm | dist=0.45 | 4 | 1.00 | 1.00 | 1.54 | 1.63 | 2.78 | 2.33 | n/a | -8.56 | -0.38 | 2.81 | 1.75 |
| dev | distance_fixed_26mm | dist=0.6 | 4 | 1.00 | 1.00 | 1.56 | 1.61 | 2.02 | 1.76 | n/a | -8.39 | 0.51 | 2.84 | 0.76 |
| dev | distance_fixed_26mm | dist=0.8 | 4 | 1.00 | 1.00 | 1.23 | 1.30 | 1.88 | 1.16 | n/a | -5.74 | -0.45 | 1.46 | -0.79 |
| dev | distance_fixed_26mm | dist=1.0 | 4 | 0.75 | 0.75 | 1.89 | 2.00 | 5.86 | 0.83 | n/a | -9.18 | -16.96 | 3.32 | -1.43 |
| dev | distance_fixed_26mm | dist=1.5 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | distance_fixed_26mm | dist=2.0 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | distance_fixed_26mm | dist=3.0 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | distance_fixed_77mm | dist=0.5 | 4 | 1.00 | 1.00 | 1.72 | 1.80 | 3.92 | 1.71 | n/a | -5.54 | 2.25 | 2.14 | 2.21 |
| dev | distance_fixed_77mm | dist=0.7 | 4 | 1.00 | 1.00 | 1.07 | 1.11 | 2.37 | 1.52 | n/a | -4.30 | -0.36 | 0.14 | 0.94 |
| dev | distance_fixed_77mm | dist=1.0 | 4 | 1.00 | 1.00 | 0.89 | 0.99 | 1.25 | 0.64 | n/a | -4.70 | -0.18 | 1.46 | -0.14 |
| dev | distance_fixed_77mm | dist=1.5 | 4 | 1.00 | 1.00 | 0.81 | 0.90 | 1.25 | 1.58 | n/a | -2.70 | -2.59 | 1.99 | -0.23 |
| dev | distance_fixed_77mm | dist=2.0 | 4 | 1.00 | 1.00 | 1.32 | 1.36 | 2.54 | 3.13 | n/a | -3.77 | -1.05 | 1.37 | -1.46 |
| dev | distance_fixed_77mm | dist=3.0 | 4 | 1.00 | 1.00 | 2.28 | 2.63 | 4.80 | 0.46 | n/a | -6.25 | -4.01 | -0.43 | -2.15 |
| dev | focal_sweep | f35=105 | 4 | 1.00 | 1.00 | 0.95 | 1.02 | 1.81 | 1.30 | n/a | -2.51 | 0.94 | 1.34 | 0.48 |
| dev | focal_sweep | f35=13 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | focal_sweep | f35=135 | 4 | 1.00 | 1.00 | 0.96 | 1.04 | 2.06 | 1.46 | n/a | -2.47 | -0.93 | 1.37 | 0.61 |
| dev | focal_sweep | f35=18 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | focal_sweep | f35=24 | 4 | 0.75 | 0.75 | 2.02 | 2.25 | 5.68 | 2.76 | n/a | -10.34 | -3.13 | -0.62 | -3.18 |
| dev | focal_sweep | f35=26 | 4 | 0.75 | 0.75 | 1.89 | 2.00 | 5.86 | 0.83 | n/a | -9.18 | -16.96 | 3.32 | -1.43 |
| dev | focal_sweep | f35=35 | 4 | 1.00 | 1.00 | 1.46 | 1.47 | 2.08 | 0.54 | n/a | -5.59 | 4.92 | 0.83 | -1.54 |
| dev | focal_sweep | f35=50 | 4 | 1.00 | 1.00 | 1.00 | 1.03 | 1.51 | 0.47 | n/a | -5.01 | -3.82 | 1.95 | -0.59 |
| dev | focal_sweep | f35=70 | 4 | 1.00 | 1.00 | 0.93 | 0.94 | 1.28 | 0.82 | n/a | -4.56 | -0.22 | 1.58 | -0.11 |
| dev | focal_sweep | f35=85 | 4 | 1.00 | 1.00 | 0.79 | 0.87 | 1.29 | 1.15 | n/a | -4.66 | -1.10 | 1.44 | 0.04 |
| dev | light_azimuth | light=az-30_el20 | 4 | 1.00 | 1.00 | 1.05 | 1.12 | 1.88 | 1.94 | n/a | -4.87 | -0.01 | 3.73 | 0.67 |
| dev | light_azimuth | light=az-60_el20 | 4 | 1.00 | 1.00 | 1.72 | 1.77 | 2.13 | 3.78 | n/a | -4.61 | -5.22 | 5.38 | -0.15 |
| dev | light_azimuth | light=az-90_el20 | 4 | 1.00 | 1.00 | 2.04 | 2.08 | 2.19 | 2.83 | n/a | -5.55 | -2.38 | 6.49 | -0.03 |
| dev | light_azimuth | light=az0_el20 | 4 | 1.00 | 1.00 | 0.97 | 1.04 | 1.84 | 1.46 | n/a | -4.94 | 2.32 | 0.90 | 0.78 |
| dev | light_azimuth | light=az30_el20 | 4 | 1.00 | 1.00 | 1.03 | 1.19 | 1.81 | 1.34 | n/a | -4.61 | 3.22 | 2.03 | 0.26 |
| dev | light_azimuth | light=az60_el20 | 4 | 1.00 | 1.00 | 1.88 | 2.00 | 3.21 | 3.87 | n/a | -2.09 | -2.01 | 1.83 | 0.04 |
| dev | light_azimuth | light=az90_el20 | 4 | 1.00 | 1.00 | 1.95 | 2.04 | 2.55 | 5.37 | n/a | -3.81 | -3.08 | 3.77 | -0.99 |
| dev | light_colour_temperature | preset=k2700 | 4 | 1.00 | 1.00 | 1.04 | 1.07 | 1.88 | 1.55 | n/a | -3.68 | 0.63 | 0.27 | -0.03 |
| dev | light_colour_temperature | preset=k3500 | 4 | 1.00 | 1.00 | 1.02 | 1.03 | 1.71 | 1.55 | n/a | -4.00 | -0.34 | 0.76 | 0.10 |
| dev | light_colour_temperature | preset=k4500 | 4 | 1.00 | 1.00 | 1.01 | 1.04 | 1.74 | 1.41 | n/a | -3.96 | -0.58 | 1.09 | 0.23 |
| dev | light_colour_temperature | preset=k6504 | 4 | 1.00 | 1.00 | 0.97 | 1.03 | 1.60 | 1.19 | n/a | -4.43 | 0.04 | 1.87 | 0.20 |
| dev | light_colour_temperature | preset=k8000 | 4 | 1.00 | 1.00 | 1.02 | 1.04 | 1.61 | 1.12 | n/a | -4.93 | -0.38 | 1.69 | 0.51 |
| dev | light_colour_temperature | preset=mixed_warm_key_cool_amb | 4 | 1.00 | 1.00 | 1.08 | 1.12 | 1.71 | 1.30 | n/a | -5.16 | -0.41 | 1.14 | -0.07 |
| dev | light_elevation | light=az20_el-30 | 4 | 1.00 | 1.00 | 1.58 | 1.68 | 3.42 | 2.62 | n/a | -1.94 | 2.43 | 8.28 | 0.29 |
| dev | light_elevation | light=az20_el0 | 4 | 1.00 | 1.00 | 1.10 | 1.28 | 2.27 | 1.48 | n/a | -3.92 | 1.26 | 4.38 | 1.24 |
| dev | light_elevation | light=az20_el30 | 4 | 1.00 | 1.00 | 1.00 | 1.04 | 1.68 | 1.29 | n/a | -4.28 | -1.24 | 2.06 | 0.02 |
| dev | light_elevation | light=az20_el60 | 4 | 1.00 | 1.00 | 2.06 | 2.12 | 2.86 | 4.37 | n/a | -2.78 | -3.22 | 6.51 | -2.78 |
| dev | light_elevation | light=az20_el80 | 4 | 1.00 | 1.00 | 1.44 | 1.52 | 2.47 | 4.80 | n/a | -5.65 | -3.61 | 4.36 | -2.83 |
| dev | light_hardness | preset=hard | 4 | 1.00 | 1.00 | 1.20 | 1.25 | 1.83 | 1.33 | n/a | -6.19 | -1.87 | 1.28 | 0.09 |
| dev | light_hardness | preset=hard_side | 4 | 1.00 | 1.00 | 2.02 | 2.07 | 2.70 | 4.50 | n/a | -4.15 | 1.79 | 6.76 | 0.32 |
| dev | light_hardness | preset=hard_top | 4 | 1.00 | 1.00 | 2.27 | 2.60 | 2.89 | 1.22 | n/a | -4.78 | -5.05 | 11.64 | -3.10 |
| dev | light_hardness | preset=medium | 4 | 1.00 | 1.00 | 0.97 | 1.03 | 1.60 | 1.19 | n/a | -4.43 | 0.04 | 1.87 | 0.20 |
| dev | light_hardness | preset=soft | 4 | 1.00 | 1.00 | 1.01 | 1.06 | 1.80 | 1.56 | n/a | -4.38 | 1.32 | 1.97 | 0.22 |
| dev | noise_exposure_colour | frontal/contrast0.6 | 4 | 1.00 | 1.00 | 1.13 | 1.16 | 1.96 | 1.39 | n/a | -3.95 | 0.84 | 1.00 | 0.23 |
| dev | noise_exposure_colour | frontal/ev+1 | 4 | 1.00 | 1.00 | 0.93 | 1.03 | 1.57 | 1.24 | n/a | -4.26 | -0.58 | 1.83 | 0.11 |
| dev | noise_exposure_colour | frontal/ev+2 | 4 | 1.00 | 1.00 | 1.24 | 1.36 | 2.44 | 1.93 | n/a | -4.16 | 3.81 | -0.46 | 1.26 |
| dev | noise_exposure_colour | frontal/ev-1 | 4 | 1.00 | 1.00 | 1.08 | 1.12 | 1.81 | 1.19 | n/a | -4.46 | 0.60 | 1.03 | 0.32 |
| dev | noise_exposure_colour | frontal/ev-2.5 | 4 | 1.00 | 1.00 | 1.11 | 1.17 | 1.75 | 1.20 | n/a | -4.97 | 1.63 | 1.38 | 0.48 |
| dev | noise_exposure_colour | frontal/gamma0.6 | 4 | 1.00 | 1.00 | 1.14 | 1.17 | 1.68 | 1.20 | n/a | -5.28 | -2.17 | 0.91 | 0.25 |
| dev | noise_exposure_colour | frontal/gamma1.7 | 4 | 1.00 | 1.00 | 1.07 | 1.17 | 1.92 | 1.22 | n/a | -3.86 | 1.44 | 1.15 | 0.21 |
| dev | noise_exposure_colour | frontal/low_light | 4 | 1.00 | 1.00 | 1.31 | 1.59 | 1.66 | 1.55 | n/a | -5.79 | 0.20 | 3.42 | -1.36 |
| dev | noise_exposure_colour | frontal/noise16 | 4 | 1.00 | 1.00 | 1.25 | 1.40 | 1.93 | 1.46 | n/a | -5.54 | -0.74 | 3.48 | -1.09 |
| dev | noise_exposure_colour | frontal/noise3 | 4 | 1.00 | 1.00 | 1.02 | 1.11 | 1.66 | 1.34 | n/a | -4.92 | -0.12 | 2.61 | 0.39 |
| dev | noise_exposure_colour | frontal/noise30 | 4 | 1.00 | 1.00 | 1.39 | 1.73 | 2.52 | 2.10 | n/a | -2.77 | 0.78 | 4.06 | -1.25 |
| dev | noise_exposure_colour | frontal/noise8 | 4 | 1.00 | 1.00 | 1.02 | 1.17 | 1.61 | 1.23 | n/a | -4.76 | -0.21 | 2.90 | 0.10 |
| dev | noise_exposure_colour | frontal/wb4000 | 4 | 1.00 | 1.00 | 1.14 | 1.16 | 1.39 | 1.35 | n/a | -6.27 | -1.74 | 0.69 | 0.69 |
| dev | noise_exposure_colour | frontal/wb5000 | 4 | 1.00 | 1.00 | 1.07 | 1.13 | 1.50 | 1.09 | n/a | -5.33 | -0.28 | 1.59 | 0.54 |
| dev | noise_exposure_colour | frontal/wb9000 | 4 | 1.00 | 1.00 | 0.97 | 1.13 | 1.71 | 1.62 | n/a | -4.06 | -0.51 | 1.96 | -0.17 |
| dev | noise_exposure_colour | selfie/contrast0.6 | 4 | 1.00 | 1.00 | 1.75 | 1.79 | 2.56 | 3.98 | n/a | -10.14 | 3.23 | 8.80 | -0.20 |
| dev | noise_exposure_colour | selfie/ev+1 | 4 | 1.00 | 1.00 | 1.68 | 1.80 | 2.21 | 3.69 | n/a | -10.39 | 2.92 | 9.74 | -0.07 |
| dev | noise_exposure_colour | selfie/ev+2 | 4 | 1.00 | 1.00 | 1.70 | 1.74 | 2.76 | 3.44 | n/a | -9.24 | 2.71 | 7.45 | 0.98 |
| dev | noise_exposure_colour | selfie/ev-1 | 4 | 1.00 | 1.00 | 1.77 | 1.81 | 2.28 | 3.84 | n/a | -10.13 | 1.14 | 9.79 | -0.37 |
| dev | noise_exposure_colour | selfie/ev-2.5 | 4 | 1.00 | 1.00 | 1.78 | 1.88 | 2.43 | 4.00 | n/a | -10.32 | 2.27 | 9.01 | -0.26 |
| dev | noise_exposure_colour | selfie/gamma0.6 | 4 | 1.00 | 1.00 | 1.77 | 1.79 | 2.12 | 4.24 | n/a | -10.30 | 0.98 | 9.83 | -0.40 |
| dev | noise_exposure_colour | selfie/gamma1.7 | 4 | 1.00 | 1.00 | 1.77 | 1.80 | 2.58 | 3.92 | n/a | -10.19 | 3.59 | 9.13 | -0.26 |
| dev | noise_exposure_colour | selfie/low_light | 4 | 1.00 | 1.00 | 1.50 | 1.72 | 2.26 | 3.36 | n/a | -10.03 | -0.08 | 11.60 | -2.25 |
| dev | noise_exposure_colour | selfie/noise16 | 4 | 1.00 | 1.00 | 1.73 | 1.78 | 2.27 | 3.58 | n/a | -10.24 | 2.00 | 10.34 | -1.28 |
| dev | noise_exposure_colour | selfie/noise3 | 4 | 1.00 | 1.00 | 1.76 | 1.78 | 2.45 | 4.09 | n/a | -10.74 | 4.18 | 10.18 | -0.15 |
| dev | noise_exposure_colour | selfie/noise30 | 4 | 1.00 | 1.00 | 2.13 | 2.26 | 4.26 | 3.76 | n/a | -5.94 | 1.06 | 13.19 | -1.90 |
| dev | noise_exposure_colour | selfie/noise8 | 4 | 1.00 | 1.00 | 1.68 | 1.76 | 2.51 | 3.94 | n/a | -10.64 | 2.84 | 10.56 | -0.64 |
| dev | noise_exposure_colour | selfie/wb4000 | 4 | 1.00 | 1.00 | 1.90 | 1.96 | 2.28 | 3.84 | n/a | -11.17 | 2.10 | 9.70 | 0.51 |
| dev | noise_exposure_colour | selfie/wb5000 | 4 | 1.00 | 1.00 | 1.85 | 1.89 | 2.27 | 3.94 | n/a | -10.67 | 2.05 | 10.30 | 0.19 |
| dev | noise_exposure_colour | selfie/wb9000 | 4 | 1.00 | 1.00 | 1.71 | 1.76 | 2.28 | 3.94 | n/a | -9.90 | 2.54 | 9.29 | -0.62 |
| dev | occlusion | frontal/bg_clutter | 4 | 1.00 | 1.00 | 1.30 | 1.42 | 2.31 | 1.13 | n/a | -4.41 | 1.29 | 1.21 | 0.93 |
| dev | occlusion | frontal/bg_dark | 4 | 1.00 | 1.00 | 1.05 | 1.23 | 1.65 | 0.91 | n/a | -4.58 | 0.66 | 1.90 | 0.42 |
| dev | occlusion | frontal/crop_chin_0.4 | 4 | 1.00 | 1.00 | 1.24 | 1.41 | 2.30 | 5.93 | n/a | 1.31 | -4.24 | 9.89 | 2.53 |
| dev | occlusion | frontal/crop_chin_0.85 | 4 | 1.00 | 1.00 | 1.39 | 1.53 | 3.83 | 1.31 | n/a | -0.88 | -0.13 | 5.85 | 2.15 |
| dev | occlusion | frontal/crop_forehead_0.5 | 4 | 1.00 | 1.00 | 1.29 | 1.33 | 2.96 | 1.32 | n/a | -0.52 | 0.82 | 2.85 | 1.59 |
| dev | occlusion | frontal/crop_left_0.6 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | occlusion | frontal/crop_tight_0.05 | 4 | 1.00 | 1.00 | 0.99 | 1.06 | 2.01 | 1.18 | n/a | -5.19 | 2.89 | 0.23 | 2.52 |
| dev | occlusion | frontal/glasses | 4 | 1.00 | 1.00 | 1.89 | 1.90 | 4.14 | 6.64 | 2.27 | -5.33 | -7.85 | 3.61 | 0.08 |
| dev | occlusion | frontal/glasses_thick | 4 | 1.00 | 1.00 | 2.12 | 2.24 | 4.99 | 8.14 | 2.57 | -5.57 | -8.62 | 2.92 | -0.15 |
| dev | occlusion | frontal/hair0.4 | 4 | 1.00 | 1.00 | 1.41 | 1.45 | 2.26 | 1.40 | 7.92 | -1.79 | 2.93 | -0.15 | 2.50 |
| dev | occlusion | frontal/hair0.8 | 4 | 1.00 | 1.00 | 1.54 | 1.68 | 1.49 | 1.52 | 4.54 | -1.82 | -0.19 | -0.85 | 1.44 |
| dev | occlusion | frontal/hair1.15 | 4 | 1.00 | 1.00 | 1.87 | 2.21 | 2.29 | 2.79 | 3.99 | -2.66 | -7.17 | -3.70 | -1.34 |
| dev | occlusion | frontal/hair_glasses_hand | 4 | 1.00 | 1.00 | 2.39 | 2.42 | 8.63 | 2.97 | 5.87 | 6.97 | -7.11 | 12.29 | 2.38 |
| dev | occlusion | frontal/hand_cheek_l | 4 | 1.00 | 1.00 | 2.59 | 2.76 | 2.92 | 6.75 | 4.91 | -1.19 | 4.62 | 3.55 | 3.53 |
| dev | occlusion | frontal/hand_chin | 4 | 1.00 | 1.00 | 1.17 | 1.19 | 2.00 | 2.59 | 3.59 | -3.44 | -4.70 | 5.71 | 1.46 |
| dev | occlusion | frontal/hand_jaw | 4 | 1.00 | 1.00 | 1.28 | 1.61 | 2.27 | 3.08 | 6.75 | -0.50 | -1.08 | 11.90 | 1.58 |
| dev | occlusion | frontal/hand_mouth | 4 | 1.00 | 1.00 | 3.28 | 3.86 | 3.29 | 4.34 | 7.55 | -1.10 | -9.79 | 15.85 | 0.47 |
| dev | occlusion | frontal/sunglasses | 4 | 1.00 | 1.00 | 1.94 | 1.98 | 3.87 | 6.41 | 2.89 | -6.06 | -6.24 | 4.00 | -0.29 |
| dev | occlusion | yaw25/bg_clutter | 4 | 1.00 | 1.00 | 1.39 | 1.55 | 5.04 | 2.40 | n/a | -9.14 | 3.38 | 2.62 | -1.41 |
| dev | occlusion | yaw25/bg_dark | 4 | 1.00 | 1.00 | 1.35 | 1.54 | 5.95 | 1.88 | n/a | -9.74 | -1.44 | 3.99 | -1.84 |
| dev | occlusion | yaw25/crop_chin_0.4 | 4 | 1.00 | 1.00 | 1.76 | 1.79 | 6.27 | 3.99 | n/a | -3.04 | 0.78 | 14.23 | 1.11 |
| dev | occlusion | yaw25/crop_chin_0.85 | 4 | 1.00 | 1.00 | 1.80 | 1.85 | 5.66 | 1.94 | n/a | -7.35 | -1.96 | 9.11 | 0.96 |
| dev | occlusion | yaw25/crop_forehead_0.5 | 4 | 1.00 | 1.00 | 1.59 | 1.65 | 5.26 | 2.66 | n/a | -7.16 | -1.13 | 6.48 | 0.44 |
| dev | occlusion | yaw25/crop_left_0.6 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | occlusion | yaw25/crop_tight_0.05 | 4 | 1.00 | 1.00 | 1.26 | 1.35 | 4.57 | 2.21 | n/a | -10.57 | 5.68 | 0.78 | 0.47 |
| dev | occlusion | yaw25/glasses | 4 | 1.00 | 1.00 | 2.56 | 2.81 | 7.65 | 2.88 | 2.78 | -8.89 | -0.44 | 3.87 | -1.13 |
| dev | occlusion | yaw25/glasses_thick | 4 | 1.00 | 1.00 | 2.57 | 2.63 | 7.82 | 2.72 | 2.07 | -9.04 | 0.05 | 3.24 | -1.81 |
| dev | occlusion | yaw25/hair0.4 | 4 | 1.00 | 1.00 | 1.55 | 1.70 | 5.13 | 2.76 | 8.33 | -6.63 | 4.54 | -0.80 | 1.70 |
| dev | occlusion | yaw25/hair0.8 | 4 | 1.00 | 1.00 | 1.82 | 1.89 | 5.47 | 3.13 | 7.18 | -5.52 | 6.93 | 2.75 | 0.60 |
| dev | occlusion | yaw25/hair1.15 | 4 | 1.00 | 1.00 | 1.71 | 1.89 | 5.73 | 3.56 | 5.01 | -5.07 | 3.66 | 0.99 | -1.44 |
| dev | occlusion | yaw25/hair_glasses_hand | 4 | 1.00 | 1.00 | 2.60 | 2.68 | 8.32 | 3.44 | 6.95 | -0.12 | -4.15 | 12.57 | 1.06 |
| dev | occlusion | yaw25/hand_cheek_l | 4 | 1.00 | 1.00 | 2.63 | 3.34 | 5.92 | 3.01 | 4.03 | -10.87 | -2.71 | 5.88 | 0.97 |
| dev | occlusion | yaw25/hand_chin | 4 | 1.00 | 1.00 | 1.61 | 1.65 | 5.18 | 2.64 | 3.88 | -9.39 | -3.77 | 3.78 | -0.29 |
| dev | occlusion | yaw25/hand_jaw | 4 | 1.00 | 1.00 | 1.88 | 2.09 | 6.15 | 3.39 | 6.96 | -6.63 | -3.48 | 10.31 | -0.08 |
| dev | occlusion | yaw25/hand_mouth | 4 | 1.00 | 1.00 | 3.19 | 3.51 | 7.00 | 5.15 | 5.93 | -5.59 | -9.28 | 8.79 | -1.68 |
| dev | occlusion | yaw25/sunglasses | 4 | 1.00 | 1.00 | 2.76 | 2.83 | 7.69 | 2.79 | 3.35 | -9.73 | 0.51 | 5.44 | -2.77 |
| dev | pitch_sweep | pitch=-10 | 4 | 1.00 | 1.00 | 1.55 | 1.61 | 3.44 | 3.65 | n/a | -1.43 | -0.90 | -9.23 | 1.36 |
| dev | pitch_sweep | pitch=-20 | 4 | 1.00 | 1.00 | 2.23 | 2.25 | 5.83 | 1.17 | n/a | 7.90 | -2.94 | -12.50 | 2.51 |
| dev | pitch_sweep | pitch=-30 | 4 | 1.00 | 1.00 | 2.57 | 2.68 | 5.36 | 1.15 | n/a | 13.46 | -6.07 | -22.54 | 2.44 |
| dev | pitch_sweep | pitch=0 | 4 | 1.00 | 1.00 | 0.97 | 1.03 | 1.60 | 1.19 | n/a | -4.43 | 0.04 | 1.87 | 0.20 |
| dev | pitch_sweep | pitch=10 | 4 | 1.00 | 1.00 | 1.49 | 1.52 | 3.84 | 2.99 | n/a | -6.64 | -1.53 | 14.81 | -2.75 |
| dev | pitch_sweep | pitch=20 | 4 | 1.00 | 1.00 | 1.95 | 2.02 | 4.44 | 2.93 | n/a | -1.27 | 2.21 | 28.49 | -4.45 |
| dev | pitch_sweep | pitch=30 | 4 | 1.00 | 1.00 | 2.35 | 2.45 | 6.23 | 3.52 | n/a | 6.88 | 3.75 | 49.31 | -7.56 |
| dev | resolution | frontal/iod120 | 4 | 1.00 | 1.00 | 1.04 | 1.18 | 1.61 | 0.98 | n/a | -4.80 | -0.19 | 1.68 | 0.25 |
| dev | resolution | frontal/iod16 | 4 | 1.00 | 1.00 | 5.59 | 5.83 | 6.20 | 5.89 | n/a | -7.33 | 4.78 | 5.09 | -0.91 |
| dev | resolution | frontal/iod200 | 4 | 1.00 | 1.00 | 0.97 | 1.03 | 1.60 | 1.19 | n/a | -4.43 | 0.04 | 1.87 | 0.20 |
| dev | resolution | frontal/iod24 | 4 | 1.00 | 1.00 | 3.29 | 3.36 | 4.03 | 2.25 | n/a | -6.91 | 1.75 | 4.02 | -0.77 |
| dev | resolution | frontal/iod32 | 4 | 1.00 | 1.00 | 2.22 | 2.40 | 2.86 | 1.36 | n/a | -6.06 | 1.19 | 3.95 | -0.85 |
| dev | resolution | frontal/iod40_upsampled | 4 | 1.00 | 1.00 | 1.30 | 1.33 | 2.06 | 1.82 | n/a | -4.64 | 1.13 | 1.96 | -0.41 |
| dev | resolution | frontal/iod45 | 4 | 1.00 | 1.00 | 1.71 | 1.73 | 2.38 | 1.17 | n/a | -5.69 | 2.43 | 3.09 | -0.35 |
| dev | resolution | frontal/iod60 | 4 | 1.00 | 1.00 | 1.43 | 1.53 | 2.13 | 0.71 | n/a | -5.28 | 0.87 | 2.30 | -0.01 |
| dev | resolution | frontal/iod80 | 4 | 1.00 | 1.00 | 1.22 | 1.31 | 1.87 | 0.86 | n/a | -4.96 | 0.19 | 1.88 | 0.16 |
| dev | resolution | yaw25/iod120 | 4 | 1.00 | 1.00 | 1.35 | 1.44 | 5.37 | 2.27 | n/a | -9.57 | 1.19 | 1.59 | -2.05 |
| dev | resolution | yaw25/iod16 | 4 | 1.00 | 1.00 | 4.79 | 5.31 | 7.09 | 4.88 | n/a | -10.47 | 2.27 | 7.26 | -2.45 |
| dev | resolution | yaw25/iod200 | 4 | 1.00 | 1.00 | 1.29 | 1.45 | 5.50 | 2.32 | n/a | -9.70 | 1.95 | 1.74 | -2.11 |
| dev | resolution | yaw25/iod24 | 4 | 1.00 | 1.00 | 2.69 | 2.78 | 4.97 | 2.68 | n/a | -10.64 | 4.52 | 2.84 | -1.78 |
| dev | resolution | yaw25/iod32 | 4 | 1.00 | 1.00 | 2.15 | 2.20 | 4.84 | 2.43 | n/a | -11.39 | 9.21 | -0.60 | -1.31 |
| dev | resolution | yaw25/iod40_upsampled | 4 | 1.00 | 1.00 | 1.45 | 1.55 | 5.14 | 2.20 | n/a | -10.54 | 0.36 | 2.46 | -1.67 |
| dev | resolution | yaw25/iod45 | 4 | 1.00 | 1.00 | 1.72 | 1.79 | 4.94 | 2.23 | n/a | -11.57 | 6.19 | 0.05 | -1.28 |
| dev | resolution | yaw25/iod60 | 4 | 1.00 | 1.00 | 1.57 | 1.62 | 5.23 | 2.06 | n/a | -10.68 | 5.78 | 0.46 | -1.56 |
| dev | resolution | yaw25/iod80 | 4 | 1.00 | 1.00 | 1.39 | 1.50 | 5.30 | 2.13 | n/a | -9.92 | 3.80 | 0.79 | -1.81 |
| dev | roll_sweep | roll=-10 | 4 | 1.00 | 1.00 | 1.29 | 1.30 | 2.12 | 1.42 | n/a | -3.39 | -3.56 | 2.03 | -0.24 |
| dev | roll_sweep | roll=-20 | 4 | 1.00 | 1.00 | 1.84 | 1.94 | 4.10 | 1.05 | n/a | 0.73 | -5.18 | 5.01 | -0.03 |
| dev | roll_sweep | roll=-30 | 4 | 1.00 | 1.00 | 2.22 | 2.33 | 6.41 | 0.93 | n/a | 3.51 | -2.86 | 6.29 | 1.72 |
| dev | roll_sweep | roll=0 | 4 | 1.00 | 1.00 | 0.97 | 1.03 | 1.60 | 1.19 | n/a | -4.43 | 0.04 | 1.87 | 0.20 |
| dev | roll_sweep | roll=10 | 4 | 1.00 | 1.00 | 1.06 | 1.16 | 1.89 | 1.66 | n/a | -5.68 | 3.48 | 1.34 | -0.38 |
| dev | roll_sweep | roll=20 | 4 | 1.00 | 1.00 | 1.32 | 1.37 | 2.26 | 1.64 | n/a | -4.17 | 3.13 | 1.42 | 0.32 |
| dev | roll_sweep | roll=30 | 4 | 1.00 | 1.00 | 1.63 | 1.76 | 3.77 | 1.42 | n/a | -0.54 | 6.23 | 4.48 | -0.05 |
| dev | scenario_mirror_selfie | sample00 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_mirror_selfie | sample01 | 4 | 0.50 | 0.50 | 4.15 | 4.98 | 10.49 | 5.15 | n/a | -11.97 | -4.18 | 9.91 | -3.06 |
| dev | scenario_mirror_selfie | sample02 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_mirror_selfie | sample03 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_mirror_selfie | sample04 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_portrait_tele | sample00 | 4 | 1.00 | 1.00 | 1.44 | 1.62 | 3.15 | 1.52 | n/a | -1.61 | -3.65 | 0.42 | -0.29 |
| dev | scenario_portrait_tele | sample01 | 4 | 1.00 | 1.00 | 1.22 | 1.34 | 2.64 | 1.67 | n/a | -1.63 | -1.23 | 3.04 | 0.01 |
| dev | scenario_portrait_tele | sample02 | 4 | 1.00 | 1.00 | 1.45 | 1.59 | 2.91 | 2.33 | n/a | -3.32 | -0.57 | 3.03 | -0.60 |
| dev | scenario_portrait_tele | sample03 | 4 | 1.00 | 1.00 | 1.26 | 1.67 | 3.04 | 1.83 | n/a | -3.40 | 0.97 | -1.40 | -1.10 |
| dev | scenario_rear_far | sample00 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_rear_far | sample01 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_rear_far | sample02 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_rear_far | sample03 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_rear_far | sample04 | 4 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dev | scenario_selfie_armslength | sample00 | 4 | 1.00 | 1.00 | 1.72 | 1.73 | 3.58 | 3.11 | n/a | -9.52 | 2.70 | 12.55 | -1.27 |
| dev | scenario_selfie_armslength | sample01 | 4 | 1.00 | 1.00 | 1.80 | 2.15 | 3.76 | 2.71 | n/a | -9.92 | 7.02 | 8.19 | -0.81 |
| dev | scenario_selfie_armslength | sample02 | 4 | 1.00 | 1.00 | 1.55 | 1.60 | 2.64 | 2.36 | n/a | -8.86 | 2.33 | 11.58 | 0.52 |
| dev | scenario_selfie_armslength | sample03 | 4 | 1.00 | 1.00 | 1.63 | 1.69 | 2.50 | 2.53 | n/a | -10.03 | 2.08 | 15.30 | -1.64 |
| dev | scenario_selfie_armslength | sample04 | 4 | 1.00 | 1.00 | 1.58 | 1.74 | 2.94 | 2.63 | n/a | -11.55 | 2.95 | 11.78 | 0.95 |
| dev | scenario_selfie_armslength | sample05 | 4 | 1.00 | 1.00 | 1.78 | 1.98 | 3.49 | 2.36 | n/a | -9.86 | 1.17 | 7.64 | 0.45 |
| dev | scenario_webcam | sample00 | 4 | 1.00 | 1.00 | 2.46 | 3.06 | 7.82 | 2.84 | n/a | -1.62 | 3.68 | 36.55 | -5.30 |
| dev | scenario_webcam | sample01 | 4 | 1.00 | 1.00 | 1.93 | 2.30 | 5.86 | 2.98 | n/a | -5.60 | -0.32 | 20.97 | -3.00 |
| dev | scenario_webcam | sample02 | 4 | 1.00 | 1.00 | 2.52 | 2.65 | 7.76 | 3.16 | n/a | -2.75 | 5.56 | 34.79 | -4.42 |
| dev | scenario_webcam | sample03 | 4 | 1.00 | 1.00 | 2.09 | 2.28 | 7.51 | 2.91 | n/a | -3.37 | 4.03 | 27.20 | -4.59 |
| dev | yaw_sweep | yaw=-10 | 4 | 1.00 | 1.00 | 1.42 | 1.44 | 2.41 | 1.35 | n/a | -3.96 | -0.60 | 4.11 | 1.99 |
| dev | yaw_sweep | yaw=-20 | 4 | 1.00 | 1.00 | 1.47 | 1.53 | 3.36 | 2.40 | n/a | -8.86 | 2.91 | 4.49 | 2.22 |
| dev | yaw_sweep | yaw=-30 | 4 | 1.00 | 1.00 | 2.39 | 2.58 | 5.98 | 3.83 | n/a | -13.55 | 6.07 | 2.73 | -3.47 |
| dev | yaw_sweep | yaw=-40 | 4 | 1.00 | 1.00 | 3.56 | 3.92 | 9.81 | 6.06 | n/a | -19.31 | 24.50 | 13.34 | -10.36 |
| dev | yaw_sweep | yaw=-50 | 4 | 1.00 | 1.00 | 4.57 | 4.87 | 13.05 | 6.81 | n/a | -21.61 | 9.23 | 12.62 | -5.86 |
| dev | yaw_sweep | yaw=-60 | 4 | 1.00 | 1.00 | 7.37 | 8.03 | 19.85 | 7.13 | n/a | -28.12 | -5.71 | 14.38 | -5.28 |
| dev | yaw_sweep | yaw=0 | 4 | 1.00 | 1.00 | 0.97 | 1.03 | 1.60 | 1.19 | n/a | -4.43 | 0.04 | 1.87 | 0.20 |
| dev | yaw_sweep | yaw=10 | 4 | 1.00 | 1.00 | 1.71 | 1.87 | 4.11 | 1.81 | n/a | -4.13 | 6.12 | -4.28 | -0.10 |
| dev | yaw_sweep | yaw=20 | 4 | 1.00 | 1.00 | 1.47 | 1.59 | 4.31 | 2.11 | n/a | -6.72 | 5.44 | -2.39 | 0.86 |
| dev | yaw_sweep | yaw=30 | 4 | 1.00 | 1.00 | 1.55 | 1.64 | 6.31 | 2.37 | n/a | -11.78 | -0.76 | 8.01 | -2.19 |
| dev | yaw_sweep | yaw=40 | 4 | 1.00 | 1.00 | 2.07 | 2.08 | 7.78 | 3.59 | n/a | -16.76 | 3.94 | 10.40 | -2.42 |
| dev | yaw_sweep | yaw=50 | 4 | 1.00 | 1.00 | 3.50 | 3.53 | 11.68 | 7.08 | n/a | -20.46 | 19.57 | 15.95 | -5.44 |
| dev | yaw_sweep | yaw=60 | 4 | 1.00 | 1.00 | 4.79 | 4.81 | 15.69 | 7.53 | n/a | -30.55 | 23.36 | 17.81 | -5.09 |
| heldout | blur | frontal/defocus5 | 5 | 1.00 | 1.00 | 1.62 | 1.70 | 2.77 | 2.78 | n/a | -6.10 | 4.57 | 1.16 | -0.82 |
| heldout | blur | frontal/gauss1.5 | 5 | 1.00 | 1.00 | 1.17 | 1.26 | 1.93 | 2.40 | n/a | -5.36 | 1.28 | 2.15 | 0.48 |
| heldout | blur | frontal/gauss3 | 5 | 1.00 | 1.00 | 1.48 | 1.60 | 2.68 | 2.79 | n/a | -6.12 | 4.78 | 1.59 | -0.50 |
| heldout | blur | frontal/gauss6 | 5 | 1.00 | 1.00 | 1.61 | 1.99 | 2.81 | 3.49 | n/a | -6.93 | 1.24 | 4.45 | -0.68 |
| heldout | blur | frontal/motion18_h | 5 | 1.00 | 1.00 | 1.20 | 1.59 | 2.02 | 2.77 | n/a | -5.05 | 2.40 | 3.02 | -0.16 |
| heldout | blur | frontal/motion9_d | 5 | 1.00 | 1.00 | 1.11 | 1.20 | 1.95 | 2.74 | n/a | -4.96 | 4.46 | 2.28 | -0.15 |
| heldout | blur | selfie/defocus5 | 5 | 1.00 | 1.00 | 1.87 | 2.03 | 2.89 | 4.83 | n/a | -11.16 | 4.80 | 8.64 | -1.71 |
| heldout | blur | selfie/gauss1.5 | 5 | 1.00 | 1.00 | 1.80 | 1.86 | 2.74 | 4.58 | n/a | -10.67 | 6.08 | 8.21 | -0.52 |
| heldout | blur | selfie/gauss3 | 5 | 1.00 | 1.00 | 1.81 | 1.95 | 2.99 | 4.90 | n/a | -10.87 | 6.04 | 8.20 | -1.58 |
| heldout | blur | selfie/gauss6 | 5 | 1.00 | 1.00 | 1.74 | 1.88 | 3.37 | 3.97 | n/a | -10.09 | 1.67 | 10.92 | -3.71 |
| heldout | blur | selfie/motion18_h | 5 | 1.00 | 1.00 | 1.71 | 1.83 | 3.35 | 3.44 | n/a | -8.07 | 5.24 | 7.73 | -1.69 |
| heldout | blur | selfie/motion9_d | 5 | 1.00 | 1.00 | 1.85 | 2.00 | 3.01 | 4.39 | n/a | -9.95 | 6.91 | 7.21 | -1.11 |
| heldout | camera_height | cam_pitch=-10 | 5 | 1.00 | 1.00 | 1.61 | 1.67 | 3.29 | 4.50 | n/a | -7.64 | 0.68 | 12.91 | -2.24 |
| heldout | camera_height | cam_pitch=-20 | 5 | 1.00 | 1.00 | 1.83 | 2.06 | 4.43 | 4.22 | n/a | -2.25 | 1.36 | 27.85 | -4.26 |
| heldout | camera_height | cam_pitch=10 | 5 | 1.00 | 1.00 | 1.44 | 1.51 | 3.28 | 23.24 | n/a | -2.53 | -3.61 | -7.89 | 1.16 |
| heldout | camera_height | cam_pitch=20 | 5 | 1.00 | 1.00 | 2.15 | 2.22 | 5.30 | 5.14 | n/a | 5.36 | -2.18 | -11.81 | 1.41 |
| heldout | compression | frontal/q10 | 5 | 1.00 | 1.00 | 1.34 | 1.50 | 2.01 | 2.62 | n/a | -5.47 | 2.30 | 0.46 | 0.87 |
| heldout | compression | frontal/q20 | 5 | 1.00 | 1.00 | 1.00 | 1.12 | 1.69 | 2.18 | n/a | -5.39 | 0.44 | 1.34 | 0.84 |
| heldout | compression | frontal/q50 | 5 | 1.00 | 1.00 | 1.07 | 1.20 | 1.73 | 2.41 | n/a | -5.12 | 2.67 | 1.47 | 0.87 |
| heldout | compression | frontal/q90 | 5 | 1.00 | 1.00 | 1.05 | 1.07 | 1.69 | 2.20 | n/a | -4.47 | 0.81 | 1.62 | 0.34 |
| heldout | compression | frontal/small_q40 | 5 | 1.00 | 1.00 | 2.36 | 2.43 | 3.36 | 3.57 | n/a | -7.54 | 0.26 | 4.63 | -1.31 |
| heldout | compression | frontal/social_then_screenshot | 5 | 1.00 | 1.00 | 1.11 | 1.14 | 1.71 | 2.25 | n/a | -5.27 | 0.74 | 2.28 | 0.44 |
| heldout | compression | frontal/webp30 | 5 | 1.00 | 1.00 | 1.00 | 1.11 | 1.94 | 2.36 | n/a | -5.25 | -1.43 | 2.41 | 0.14 |
| heldout | compression | selfie/q10 | 5 | 1.00 | 1.00 | 1.63 | 1.74 | 2.38 | 3.65 | n/a | -10.04 | 4.90 | 7.31 | -0.10 |
| heldout | compression | selfie/q20 | 5 | 1.00 | 1.00 | 1.68 | 1.71 | 2.31 | 4.27 | n/a | -10.30 | 2.40 | 9.81 | 0.02 |
| heldout | compression | selfie/q50 | 5 | 1.00 | 1.00 | 1.76 | 1.83 | 2.25 | 4.38 | n/a | -10.59 | 5.26 | 9.28 | -0.26 |
| heldout | compression | selfie/q90 | 5 | 1.00 | 1.00 | 1.70 | 1.78 | 2.26 | 4.33 | n/a | -10.29 | 4.16 | 8.10 | -0.10 |
| heldout | compression | selfie/small_q40 | 5 | 1.00 | 1.00 | 2.44 | 2.63 | 3.18 | 3.29 | n/a | -10.37 | 0.16 | 11.54 | -3.13 |
| heldout | compression | selfie/social_then_screenshot | 5 | 1.00 | 1.00 | 1.71 | 1.77 | 2.50 | 4.16 | n/a | -10.31 | 5.47 | 9.69 | -0.66 |
| heldout | compression | selfie/webp30 | 5 | 1.00 | 1.00 | 1.61 | 1.84 | 2.70 | 4.72 | n/a | -10.84 | 2.38 | 7.99 | -0.82 |
| heldout | crop_equivalence | tele_direct | 5 | 1.00 | 1.00 | 1.16 | 1.20 | 1.83 | 2.83 | n/a | -6.95 | 0.71 | 1.77 | 0.44 |
| heldout | crop_equivalence | wide_full | 5 | 1.00 | 1.00 | 1.36 | 1.59 | 1.98 | 2.90 | n/a | -9.24 | 0.49 | 1.64 | 0.68 |
| heldout | crop_equivalence | wide_hires | 5 | 1.00 | 1.00 | 1.16 | 1.20 | 1.83 | 2.84 | n/a | -6.95 | 0.71 | 1.77 | 0.44 |
| heldout | distance_dolly | dist=0.28 | 5 | 1.00 | 1.00 | 2.19 | 2.22 | 5.31 | 3.46 | n/a | -11.79 | 0.64 | 5.86 | 2.61 |
| heldout | distance_dolly | dist=0.35 | 5 | 1.00 | 1.00 | 1.83 | 1.99 | 4.40 | 3.27 | n/a | -9.77 | 1.59 | 2.38 | 2.04 |
| heldout | distance_dolly | dist=0.45 | 5 | 1.00 | 1.00 | 1.65 | 1.76 | 2.96 | 3.46 | n/a | -8.57 | -0.86 | 2.67 | 1.87 |
| heldout | distance_dolly | dist=0.6 | 5 | 1.00 | 1.00 | 1.40 | 1.57 | 2.09 | 2.27 | n/a | -7.14 | -0.69 | 2.77 | 0.91 |
| heldout | distance_dolly | dist=0.85 | 5 | 1.00 | 1.00 | 1.12 | 1.31 | 2.13 | 2.09 | n/a | -4.44 | -0.30 | 1.90 | 0.37 |
| heldout | distance_dolly | dist=1.2 | 5 | 1.00 | 1.00 | 1.03 | 1.18 | 1.69 | 1.86 | n/a | -3.13 | 2.05 | 1.79 | -0.32 |
| heldout | distance_dolly | dist=1.8 | 5 | 1.00 | 1.00 | 1.00 | 1.02 | 1.51 | 1.49 | n/a | -2.69 | -0.40 | 1.49 | -0.57 |
| heldout | distance_dolly | dist=2.5 | 5 | 1.00 | 1.00 | 0.86 | 0.96 | 1.21 | 20.53 | n/a | -1.80 | -0.64 | 0.99 | -0.73 |
| heldout | distance_fixed_26mm | dist=0.28 | 5 | 1.00 | 1.00 | 1.83 | 1.97 | 4.51 | 3.68 | n/a | -12.72 | 5.20 | 3.27 | 1.42 |
| heldout | distance_fixed_26mm | dist=0.4 | 5 | 1.00 | 1.00 | 1.89 | 2.12 | 4.13 | 3.61 | n/a | -8.61 | 2.44 | 2.93 | 2.49 |
| heldout | distance_fixed_26mm | dist=0.5 | 5 | 1.00 | 1.00 | 1.58 | 1.64 | 2.55 | 2.97 | n/a | -8.22 | -1.68 | 0.27 | 0.34 |
| heldout | distance_fixed_26mm | dist=0.7 | 5 | 1.00 | 1.00 | 1.66 | 1.70 | 2.28 | 2.69 | n/a | -7.34 | -0.10 | 1.85 | -1.32 |
| heldout | distance_fixed_26mm | dist=1.2 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | distance_fixed_26mm | dist=1.8 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | distance_fixed_26mm | dist=2.5 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | distance_fixed_77mm | dist=0.6 | 5 | 1.00 | 1.00 | 1.44 | 1.54 | 3.39 | 2.63 | n/a | -4.52 | 0.92 | -0.02 | 1.13 |
| heldout | distance_fixed_77mm | dist=0.85 | 5 | 1.00 | 1.00 | 0.96 | 1.04 | 1.63 | 2.37 | n/a | -5.14 | 0.86 | 0.70 | 0.14 |
| heldout | distance_fixed_77mm | dist=1.2 | 5 | 1.00 | 1.00 | 0.84 | 0.97 | 1.33 | 2.30 | n/a | -3.77 | 1.19 | 1.74 | -0.07 |
| heldout | distance_fixed_77mm | dist=2.5 | 5 | 1.00 | 1.00 | 1.41 | 1.49 | 2.10 | 20.84 | n/a | -3.22 | 0.45 | 1.15 | -2.08 |
| heldout | focal_sweep | f35=120 | 5 | 1.00 | 1.00 | 0.83 | 0.94 | 1.95 | 2.12 | n/a | -2.31 | 0.08 | 1.03 | 0.34 |
| heldout | focal_sweep | f35=16 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | focal_sweep | f35=28 | 5 | 1.00 | 1.00 | 1.18 | 1.54 | 2.38 | 2.68 | n/a | -6.50 | -3.46 | 2.84 | -1.37 |
| heldout | focal_sweep | f35=40 | 5 | 1.00 | 1.00 | 1.34 | 1.56 | 1.97 | 2.61 | n/a | -6.19 | 0.05 | 0.69 | -0.96 |
| heldout | focal_sweep | f35=60 | 5 | 1.00 | 1.00 | 0.90 | 1.08 | 1.44 | 1.86 | n/a | -4.16 | 0.08 | 1.31 | 0.17 |
| heldout | focal_sweep | f35=77 | 5 | 1.00 | 1.00 | 0.88 | 1.01 | 1.36 | 2.62 | n/a | -5.23 | -0.22 | 1.64 | 0.26 |
| heldout | light_azimuth | light=az-45_el30 | 5 | 1.00 | 1.00 | 0.99 | 1.11 | 1.69 | 2.99 | n/a | -5.89 | -2.12 | 3.70 | -0.12 |
| heldout | light_azimuth | light=az-75_el10 | 5 | 1.00 | 1.00 | 1.81 | 1.87 | 2.05 | 2.81 | n/a | -4.59 | -4.67 | 7.25 | 0.97 |
| heldout | light_azimuth | light=az15_el15 | 5 | 1.00 | 1.00 | 1.17 | 1.37 | 1.76 | 2.34 | n/a | -4.19 | 2.38 | 2.31 | 0.49 |
| heldout | light_azimuth | light=az45_el30 | 5 | 1.00 | 1.00 | 1.14 | 1.30 | 1.68 | 3.12 | n/a | -5.09 | 3.33 | 4.55 | -0.12 |
| heldout | light_azimuth | light=az75_el10 | 5 | 1.00 | 1.00 | 1.56 | 1.62 | 1.80 | 4.57 | n/a | -5.17 | -1.88 | 4.18 | -0.10 |
| heldout | light_colour_temperature | preset=k3500 | 5 | 1.00 | 1.00 | 1.06 | 1.24 | 1.84 | 2.30 | n/a | -5.25 | 0.26 | 1.67 | 0.20 |
| heldout | light_colour_temperature | preset=k6504 | 5 | 1.00 | 1.00 | 1.04 | 1.09 | 1.79 | 2.34 | n/a | -4.70 | 0.94 | 2.10 | 0.27 |
| heldout | light_colour_temperature | preset=k8000 | 5 | 1.00 | 1.00 | 1.08 | 1.10 | 1.65 | 2.32 | n/a | -4.99 | 1.18 | 1.51 | 0.50 |
| heldout | light_colour_temperature | preset=mixed_cool_key_warm_amb | 5 | 1.00 | 1.00 | 1.02 | 1.15 | 1.52 | 2.23 | n/a | -4.69 | -0.16 | 1.37 | 0.30 |
| heldout | light_elevation | light=az-10_el-20 | 5 | 1.00 | 1.00 | 1.14 | 1.14 | 1.87 | 2.87 | n/a | -4.53 | 0.63 | 4.50 | 0.64 |
| heldout | light_elevation | light=az-10_el45 | 5 | 1.00 | 1.00 | 1.13 | 1.18 | 1.75 | 2.17 | n/a | -4.81 | -3.16 | 4.24 | -0.35 |
| heldout | light_elevation | light=az-10_el70 | 5 | 1.00 | 1.00 | 1.22 | 1.78 | 2.31 | 4.42 | n/a | -3.56 | -2.47 | 6.02 | -2.98 |
| heldout | light_hardness | preset=hard | 5 | 1.00 | 1.00 | 1.18 | 1.40 | 1.91 | 3.08 | n/a | -6.17 | -2.52 | 0.66 | -0.20 |
| heldout | light_hardness | preset=hard_side | 5 | 1.00 | 1.00 | 2.07 | 2.22 | 2.77 | 4.70 | n/a | -4.20 | -0.02 | 7.54 | 0.35 |
| heldout | light_hardness | preset=low_key | 5 | 1.00 | 1.00 | 1.64 | 1.86 | 2.21 | 5.28 | n/a | -7.88 | -4.00 | 1.94 | 0.49 |
| heldout | light_hardness | preset=soft | 5 | 1.00 | 1.00 | 0.98 | 1.11 | 1.61 | 2.39 | n/a | -5.27 | 2.08 | 1.34 | 0.30 |
| heldout | noise_exposure_colour | frontal/ev+1.5 | 5 | 1.00 | 1.00 | 1.03 | 1.11 | 1.74 | 2.10 | n/a | -5.44 | -0.17 | 1.54 | 0.62 |
| heldout | noise_exposure_colour | frontal/ev-1.8 | 5 | 1.00 | 1.00 | 1.09 | 1.18 | 1.58 | 2.22 | n/a | -5.32 | 1.77 | 1.86 | 0.44 |
| heldout | noise_exposure_colour | frontal/gamma0.75 | 5 | 1.00 | 1.00 | 1.07 | 1.19 | 1.58 | 2.26 | n/a | -4.89 | -0.25 | 1.48 | 0.09 |
| heldout | noise_exposure_colour | frontal/low_light_strong | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | noise_exposure_colour | frontal/noise22 | 5 | 1.00 | 1.00 | 1.46 | 1.58 | 2.24 | 2.74 | n/a | -4.90 | 0.33 | 2.15 | -1.06 |
| heldout | noise_exposure_colour | frontal/noise5 | 5 | 1.00 | 1.00 | 1.08 | 1.14 | 1.61 | 2.75 | n/a | -5.16 | 0.50 | 2.88 | 0.46 |
| heldout | noise_exposure_colour | frontal/wb10000 | 5 | 1.00 | 1.00 | 1.03 | 1.19 | 1.75 | 2.39 | n/a | -4.29 | 0.82 | 1.74 | 0.14 |
| heldout | noise_exposure_colour | frontal/wb4500 | 5 | 1.00 | 1.00 | 1.12 | 1.26 | 1.51 | 2.32 | n/a | -6.27 | -0.48 | 0.71 | 0.87 |
| heldout | noise_exposure_colour | selfie/ev+1.5 | 5 | 1.00 | 1.00 | 1.80 | 1.97 | 2.83 | 4.00 | n/a | -10.39 | 3.34 | 7.76 | -0.15 |
| heldout | noise_exposure_colour | selfie/ev-1.8 | 5 | 1.00 | 1.00 | 1.75 | 1.89 | 2.32 | 4.43 | n/a | -10.33 | 4.09 | 8.82 | -0.08 |
| heldout | noise_exposure_colour | selfie/gamma0.75 | 5 | 1.00 | 1.00 | 1.73 | 1.78 | 2.25 | 4.23 | n/a | -10.25 | 2.74 | 8.45 | -0.15 |
| heldout | noise_exposure_colour | selfie/low_light_strong | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | noise_exposure_colour | selfie/noise22 | 5 | 1.00 | 1.00 | 1.71 | 1.95 | 2.81 | 4.28 | n/a | -9.48 | 1.46 | 9.23 | -1.59 |
| heldout | noise_exposure_colour | selfie/noise5 | 5 | 1.00 | 1.00 | 1.73 | 1.88 | 2.54 | 4.29 | n/a | -10.81 | 6.29 | 9.52 | -0.57 |
| heldout | noise_exposure_colour | selfie/wb10000 | 5 | 1.00 | 1.00 | 1.76 | 1.89 | 2.28 | 4.19 | n/a | -10.05 | 3.95 | 8.04 | -0.32 |
| heldout | noise_exposure_colour | selfie/wb4500 | 5 | 1.00 | 1.00 | 1.90 | 2.07 | 2.32 | 3.99 | n/a | -10.68 | 3.10 | 9.54 | 0.34 |
| heldout | occlusion | frontal/bg_bright | 5 | 1.00 | 1.00 | 1.16 | 1.31 | 1.85 | 2.19 | n/a | -5.04 | -0.31 | 2.77 | 0.82 |
| heldout | occlusion | frontal/bg_gradient | 5 | 1.00 | 1.00 | 1.03 | 1.15 | 1.93 | 2.33 | n/a | -4.53 | 1.36 | 1.83 | 0.65 |
| heldout | occlusion | frontal/crop_chin_0.6 | 5 | 1.00 | 1.00 | 1.14 | 1.28 | 2.01 | 3.84 | n/a | 0.33 | -2.92 | 11.43 | 1.56 |
| heldout | occlusion | frontal/crop_forehead_0.9 | 5 | 1.00 | 1.00 | 1.46 | 1.63 | 3.17 | 1.48 | n/a | 0.74 | 2.46 | 1.61 | 1.31 |
| heldout | occlusion | frontal/crop_right_0.6 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | occlusion | frontal/glasses_tinted | 5 | 1.00 | 1.00 | 1.86 | 2.03 | 4.16 | 7.17 | 2.24 | -5.69 | -5.34 | 3.13 | -0.41 |
| heldout | occlusion | frontal/hair0.6 | 5 | 1.00 | 1.00 | 1.40 | 1.44 | 1.64 | 2.38 | 5.86 | -3.11 | 1.47 | -1.68 | 3.21 |
| heldout | occlusion | frontal/hair1.0 | 5 | 1.00 | 1.00 | 1.35 | 1.58 | 1.70 | 1.82 | 4.04 | -2.91 | -3.51 | -2.51 | 0.63 |
| heldout | occlusion | frontal/hand_cheek_r | 5 | 1.00 | 1.00 | 1.73 | 1.95 | 4.05 | 5.22 | 2.46 | -3.60 | -7.61 | 9.88 | -1.32 |
| heldout | occlusion | frontal/hand_mouth_big | 5 | 1.00 | 1.00 | 3.27 | 3.65 | 5.15 | 12.21 | 7.18 | -0.10 | -10.17 | 19.25 | 0.53 |
| heldout | occlusion | yaw25/bg_bright | 5 | 1.00 | 1.00 | 1.60 | 1.68 | 5.29 | 2.21 | n/a | -11.49 | -0.62 | 3.09 | -1.37 |
| heldout | occlusion | yaw25/bg_gradient | 5 | 1.00 | 1.00 | 1.49 | 1.63 | 5.15 | 2.24 | n/a | -10.96 | 0.69 | 2.02 | -1.57 |
| heldout | occlusion | yaw25/crop_chin_0.6 | 5 | 1.00 | 1.00 | 1.89 | 2.03 | 5.16 | 3.30 | n/a | -6.58 | -1.10 | 14.20 | 1.65 |
| heldout | occlusion | yaw25/crop_forehead_0.9 | 5 | 1.00 | 1.00 | 1.68 | 1.78 | 4.61 | 3.07 | n/a | -6.38 | 0.75 | 4.53 | 1.35 |
| heldout | occlusion | yaw25/crop_right_0.6 | 5 | 1.00 | 1.00 | 2.49 | 2.64 | 4.16 | 3.85 | n/a | -11.49 | 9.02 | 2.42 | 0.07 |
| heldout | occlusion | yaw25/glasses_tinted | 5 | 1.00 | 1.00 | 2.61 | 2.87 | 6.97 | 3.49 | 2.69 | -10.38 | 0.83 | 3.10 | -1.14 |
| heldout | occlusion | yaw25/hair0.6 | 5 | 1.00 | 1.00 | 1.58 | 1.66 | 4.15 | 2.83 | 7.11 | -7.67 | 3.04 | 1.76 | 2.30 |
| heldout | occlusion | yaw25/hair1.0 | 5 | 1.00 | 1.00 | 1.80 | 1.86 | 4.55 | 3.61 | 5.93 | -5.94 | 4.37 | 2.68 | 0.72 |
| heldout | occlusion | yaw25/hand_cheek_r | 5 | 1.00 | 1.00 | 2.63 | 3.01 | 5.84 | 4.69 | 4.66 | -14.93 | 6.11 | 14.46 | 4.09 |
| heldout | occlusion | yaw25/hand_mouth_big | 5 | 1.00 | 1.00 | 4.06 | 5.10 | 7.95 | 6.03 | 9.04 | -4.44 | -8.47 | 14.81 | 0.15 |
| heldout | pitch_sweep | pitch=-15 | 5 | 1.00 | 1.00 | 1.61 | 1.91 | 3.47 | 28.53 | n/a | 0.10 | 3.37 | -13.03 | 1.29 |
| heldout | pitch_sweep | pitch=-25 | 5 | 1.00 | 1.00 | 2.25 | 2.38 | 5.71 | 4.64 | n/a | 8.01 | -2.12 | -18.28 | 2.12 |
| heldout | pitch_sweep | pitch=-5 | 5 | 1.00 | 1.00 | 1.15 | 1.29 | 2.17 | 1.84 | n/a | -4.56 | 0.21 | -3.01 | 1.27 |
| heldout | pitch_sweep | pitch=0 | 5 | 1.00 | 1.00 | 1.04 | 1.09 | 1.79 | 2.34 | n/a | -4.70 | 0.94 | 2.10 | 0.27 |
| heldout | pitch_sweep | pitch=15 | 5 | 1.00 | 1.00 | 1.71 | 1.73 | 3.75 | 3.96 | n/a | -4.84 | 0.10 | 20.13 | -3.09 |
| heldout | pitch_sweep | pitch=25 | 5 | 1.00 | 1.00 | 1.99 | 2.22 | 5.65 | 3.42 | n/a | 2.07 | 3.97 | 36.12 | -6.39 |
| heldout | pitch_sweep | pitch=5 | 5 | 1.00 | 1.00 | 1.30 | 1.49 | 1.97 | 4.21 | n/a | -6.63 | 2.51 | 6.71 | -1.37 |
| heldout | resolution | frontal/iod150 | 5 | 1.00 | 1.00 | 1.09 | 1.14 | 1.76 | 2.22 | n/a | -4.82 | 0.36 | 2.05 | 0.41 |
| heldout | resolution | frontal/iod20 | 5 | 1.00 | 1.00 | 3.64 | 4.23 | 4.27 | 3.30 | n/a | -7.33 | 2.38 | 3.68 | -0.35 |
| heldout | resolution | frontal/iod28 | 5 | 1.00 | 1.00 | 2.70 | 2.95 | 3.40 | 2.39 | n/a | -7.45 | 3.82 | 2.82 | -0.76 |
| heldout | resolution | frontal/iod30_upsampled | 5 | 1.00 | 1.00 | 1.48 | 1.77 | 2.27 | 3.01 | n/a | -5.26 | 3.29 | 2.10 | -0.60 |
| heldout | resolution | frontal/iod38 | 5 | 1.00 | 1.00 | 1.99 | 2.16 | 2.49 | 2.23 | n/a | -6.30 | 2.62 | 3.14 | -0.40 |
| heldout | resolution | frontal/iod70 | 5 | 1.00 | 1.00 | 1.44 | 1.52 | 2.02 | 2.32 | n/a | -5.70 | 1.60 | 2.23 | 0.43 |
| heldout | resolution | yaw25/iod150 | 5 | 1.00 | 1.00 | 1.39 | 1.45 | 4.86 | 2.32 | n/a | -10.57 | -0.41 | 1.87 | -1.21 |
| heldout | resolution | yaw25/iod20 | 5 | 1.00 | 1.00 | 3.54 | 4.06 | 5.38 | 5.37 | n/a | -10.70 | 3.46 | 3.25 | -1.59 |
| heldout | resolution | yaw25/iod28 | 5 | 1.00 | 1.00 | 2.48 | 2.54 | 4.07 | 3.34 | n/a | -11.66 | 5.66 | 0.68 | -1.15 |
| heldout | resolution | yaw25/iod30_upsampled | 5 | 1.00 | 1.00 | 1.63 | 1.73 | 4.24 | 3.09 | n/a | -11.17 | 2.71 | 1.63 | -1.20 |
| heldout | resolution | yaw25/iod38 | 5 | 1.00 | 1.00 | 1.78 | 1.92 | 4.40 | 2.91 | n/a | -11.93 | 5.78 | 0.07 | -1.06 |
| heldout | resolution | yaw25/iod70 | 5 | 1.00 | 1.00 | 1.59 | 1.64 | 4.57 | 2.53 | n/a | -11.51 | 0.66 | 0.16 | -1.47 |
| heldout | roll_sweep | roll=-15 | 5 | 1.00 | 1.00 | 1.53 | 1.61 | 3.26 | 2.46 | n/a | -1.88 | -6.19 | 3.15 | -0.72 |
| heldout | roll_sweep | roll=-25 | 5 | 1.00 | 1.00 | 2.03 | 2.27 | 5.60 | 1.97 | n/a | 1.93 | -3.84 | 6.38 | 0.61 |
| heldout | roll_sweep | roll=-5 | 5 | 1.00 | 1.00 | 1.06 | 1.16 | 1.72 | 2.20 | n/a | -4.76 | -2.57 | 2.04 | -0.05 |
| heldout | roll_sweep | roll=0 | 5 | 1.00 | 1.00 | 1.04 | 1.09 | 1.79 | 2.34 | n/a | -4.70 | 0.94 | 2.10 | 0.27 |
| heldout | roll_sweep | roll=15 | 5 | 1.00 | 1.00 | 1.27 | 1.46 | 1.94 | 2.32 | n/a | -5.46 | 4.11 | 1.87 | -0.11 |
| heldout | roll_sweep | roll=25 | 5 | 1.00 | 1.00 | 1.56 | 1.67 | 3.15 | 2.02 | n/a | -2.89 | 4.82 | 2.25 | 0.21 |
| heldout | roll_sweep | roll=5 | 5 | 1.00 | 1.00 | 1.12 | 1.21 | 1.72 | 2.27 | n/a | -5.91 | 3.32 | 1.91 | -0.03 |
| heldout | scenario_mirror_selfie | sample00 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_mirror_selfie | sample01 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_mirror_selfie | sample02 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_mirror_selfie | sample03 | 5 | 0.20 | 0.20 | 4.12 | 4.12 | 12.23 | 11.14 | n/a | -13.25 | -8.97 | 20.46 | -2.30 |
| heldout | scenario_mirror_selfie | sample04 | 5 | 0.20 | 0.20 | 4.44 | 4.44 | 16.83 | 4.25 | n/a | -14.25 | -9.73 | 19.00 | -2.16 |
| heldout | scenario_portrait_tele | sample00 | 5 | 1.00 | 1.00 | 1.29 | 1.43 | 3.46 | 2.96 | n/a | -3.83 | 3.52 | 4.24 | -1.69 |
| heldout | scenario_portrait_tele | sample01 | 5 | 1.00 | 1.00 | 1.40 | 1.74 | 3.33 | 2.75 | n/a | -1.04 | 0.10 | 2.18 | 0.28 |
| heldout | scenario_portrait_tele | sample02 | 5 | 1.00 | 1.00 | 1.46 | 1.62 | 4.07 | 3.25 | n/a | -4.56 | 2.66 | 5.98 | -0.92 |
| heldout | scenario_portrait_tele | sample03 | 5 | 1.00 | 1.00 | 1.25 | 1.84 | 2.52 | 2.14 | n/a | -4.13 | 1.26 | 1.66 | 1.53 |
| heldout | scenario_rear_far | sample00 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_rear_far | sample01 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_rear_far | sample02 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_rear_far | sample03 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_rear_far | sample04 | 5 | 0.00 | 0.00 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| heldout | scenario_selfie_armslength | sample00 | 5 | 1.00 | 1.00 | 1.70 | 1.98 | 3.16 | 3.81 | n/a | -10.48 | 3.65 | 9.11 | -0.29 |
| heldout | scenario_selfie_armslength | sample01 | 5 | 1.00 | 1.00 | 1.54 | 1.94 | 2.96 | 4.60 | n/a | -9.65 | 5.24 | 9.26 | -2.38 |
| heldout | scenario_selfie_armslength | sample02 | 5 | 1.00 | 1.00 | 1.79 | 1.88 | 3.34 | 3.06 | n/a | -10.33 | 5.11 | 10.13 | -0.90 |
| heldout | scenario_selfie_armslength | sample03 | 5 | 1.00 | 1.00 | 1.65 | 1.73 | 2.66 | 4.25 | n/a | -8.88 | 1.87 | 13.71 | -0.87 |
| heldout | scenario_selfie_armslength | sample04 | 5 | 1.00 | 1.00 | 1.64 | 1.67 | 2.53 | 3.82 | n/a | -9.62 | 3.73 | 10.74 | -0.32 |
| heldout | scenario_selfie_armslength | sample05 | 5 | 1.00 | 1.00 | 1.73 | 2.15 | 3.73 | 3.49 | n/a | -9.01 | 3.49 | 13.79 | -1.18 |
| heldout | scenario_webcam | sample00 | 5 | 1.00 | 1.00 | 1.74 | 2.30 | 4.56 | 3.46 | n/a | -6.74 | 4.93 | 20.23 | -2.89 |
| heldout | scenario_webcam | sample01 | 5 | 1.00 | 1.00 | 2.02 | 2.76 | 4.88 | 4.21 | n/a | -6.35 | 4.60 | 25.91 | -3.52 |
| heldout | scenario_webcam | sample02 | 5 | 1.00 | 1.00 | 2.54 | 2.90 | 8.59 | 4.47 | n/a | -5.98 | 3.84 | 26.12 | -2.62 |
| heldout | scenario_webcam | sample03 | 5 | 1.00 | 1.00 | 2.37 | 2.60 | 7.58 | 3.73 | n/a | -3.48 | 3.80 | 33.84 | -5.32 |
| heldout | yaw_sweep | yaw=-15 | 5 | 1.00 | 1.00 | 1.44 | 1.70 | 3.51 | 2.80 | n/a | -6.09 | 0.21 | 5.57 | 3.54 |
| heldout | yaw_sweep | yaw=-25 | 5 | 1.00 | 1.00 | 1.87 | 2.17 | 5.42 | 3.50 | n/a | -10.77 | 4.44 | 4.24 | -1.78 |
| heldout | yaw_sweep | yaw=-35 | 5 | 1.00 | 1.00 | 3.03 | 3.61 | 8.06 | 6.10 | n/a | -16.41 | 17.10 | 8.55 | -5.87 |
| heldout | yaw_sweep | yaw=-45 | 5 | 1.00 | 1.00 | 4.05 | 4.48 | 11.84 | 6.65 | n/a | -21.80 | 20.85 | 9.89 | -9.58 |
| heldout | yaw_sweep | yaw=-5 | 5 | 1.00 | 1.00 | 1.42 | 1.61 | 2.29 | 1.44 | n/a | -4.30 | -0.44 | 3.53 | 0.94 |
| heldout | yaw_sweep | yaw=-55 | 5 | 1.00 | 1.00 | 6.32 | 7.21 | 16.26 | 7.52 | n/a | -26.66 | -0.87 | 12.17 | -1.37 |
| heldout | yaw_sweep | yaw=0 | 5 | 1.00 | 1.00 | 1.04 | 1.09 | 1.79 | 2.34 | n/a | -4.70 | 0.94 | 2.10 | 0.27 |
| heldout | yaw_sweep | yaw=15 | 5 | 1.00 | 1.00 | 1.62 | 1.77 | 3.48 | 2.33 | n/a | -6.27 | 6.19 | -2.09 | 0.59 |
| heldout | yaw_sweep | yaw=25 | 5 | 1.00 | 1.00 | 1.37 | 1.45 | 4.99 | 2.39 | n/a | -10.51 | 0.48 | 1.69 | -1.12 |
| heldout | yaw_sweep | yaw=35 | 5 | 1.00 | 1.00 | 2.01 | 2.17 | 6.49 | 3.29 | n/a | -14.99 | -0.41 | 8.64 | -2.21 |
| heldout | yaw_sweep | yaw=45 | 5 | 1.00 | 1.00 | 3.02 | 3.10 | 9.39 | 5.75 | n/a | -18.07 | 10.75 | 13.46 | -4.25 |
| heldout | yaw_sweep | yaw=5 | 5 | 1.00 | 1.00 | 1.52 | 1.64 | 3.81 | 2.66 | n/a | -4.17 | 4.85 | -1.74 | -0.49 |
| heldout | yaw_sweep | yaw=55 | 5 | 1.00 | 1.00 | 4.46 | 4.77 | 11.97 | 9.04 | n/a | -21.61 | 18.71 | 14.95 | -5.13 |

Plots: `validation/results/plots/` (pose_landmark_error.png, ratio_drift_{yaw,pitch,roll,distance}.png, degradation_*.png).
