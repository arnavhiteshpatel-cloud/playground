# ROBUSTNESS_SPEC_DRAFT — Imperfect photographs & videos (Team 6, Photography & Optics)

Version: DRAFT v0.1, 2026-12-02. Status: for engineering review and validation planning. Not yet validated.

Companion files: `formulas.md` (all derivations, eq. numbers referenced below), `sources.json` (ids in **[S:id]**), `derivations/sensitivity_sim.py` + `sensitivity_sim_output.txt` (pinhole simulation on the MediaPipe canonical mesh).

Labels: **[S:id]** sourced; **[DERIVED]** computed by us (formulas.md); **[TBC]** threshold/default to be calibrated by the validation team; **[TBV]** claim to be validated. Every numeric default in this spec that is not **[S:…]** is a *starting value*, not an established fact.

> Note on deliverables: a separate narrative `REPORT.md` could not be written by this agent (the harness refused that file write for sub-agents). The narrative evidence base is therefore condensed into **Part 0** below; together with `formulas.md` it contains everything the report would have held. The coordinator may split Part 0 into `REPORT.md`.

---

## Part 0 — Evidence base (condensed narrative review)

### 0.1 Perspective (camera distance)
* Shape depends on camera position only; focal length/zoom/crop change scale and pixel count, not proportions — "crops of two images taken from the same distance would be identical, apart from sampling resolution" **[S:burgos_artizzu_2014]**; perceived selfie distortion is additionally a viewing-distance effect **[S:cooper_banks_2018]**.
* Magnification ratio between a near plane (depth D+δ1) and a far plane (D+δ2): `(D+δ2)/(D+δ1)` ≈ `1 + Δ/D` (formulas.md eq. 2).
* Ward et al.: nasal breadth / bizygomatic breadth +30 % (men) / +29 % (women) at 12 in vs orthographic; ≈ no difference at 5 ft **[S:ward_2018]**. Our model reproduces these exactly when the 12 in is measured to the nose tip, and gives ≈ 6 % at 5 ft vs orthographic **[DERIVED]**.
* Derived bias of nose:face-width vs orthographic (canonical mesh / Ward male depths): 0.30 m +25 / +31 %; 0.50 m +15 / +19 %; 1.0 m +8 / +10 %; 1.5 m +5 / +6.5 %; 2.0 m +4 / +5 %; 3.0 m +2.6 / +3.3 % **[DERIVED]**. Distance for bias < 10 / 5 / 2 %: 0.8 / 1.6 / 4 m **[DERIVED]**.
* Empirical: smartphone midface vertical stretch 18 % at 8 in, 12 % at 12 in; DSLR 24–50 mm at 8 in 12–19 % **[S:derakhshan_2023]**; fWHR smaller in 45 cm vs 135 cm photos, close photos rated less attractive/trustworthy (d ≈ 0.14–0.36) **[S:bryan_2012]**; face depth ≈ 10 cm, ≥ 5 m ≈ orthographic, shape-only distance regression R² ≈ 0.5 **[S:burgos_artizzu_2014]**; target "good portrait" distance 1.4–2 m, learned distance error 8.2 % (synthetic) **[S:zhao_2019]**; close-up selfies typically 20–60 cm **[S:disco_2024]**; ISO/IEC 39794-5:2019 camera–subject distance 0.7–4 m **[S:merkle_2022]** (standard itself not accessed **[S:iso_39794_5_2019]**).
* Correction literature: 3D-model warping **[S:fried_2016]**, learned flow **[S:zhao_2019]**, 3D-GAN re-rendering **[S:disco_2024][S:super_2024]**, wide-angle face-aware warps **[S:shih_2019][S:tan_2021]**. Perspective ambiguity: different faces at different distances can produce the same 2D landmarks **[S:bas_smith_2019]**.

### 0.2 Smartphone realities
* iPhone 16 Pro: 13 mm (120°), 24 mm, 48 mm "2x" sensor crop, 120 mm 5x (20°); front 12 MP f/1.9, no published focal length; lens correction on ultra-wide and front camera **[S:apple_iphone16pro_specs]**. Pixel: front 87–103° FOV (≈ 17–23 mm-equivalent if diagonal), wide 82°, 5x tele 22–23° **[S:google_pixel_specs; DERIVED conversion]**.
* EXIF: `FocalLength`, `FocalLengthIn35mmFormat` (= EXIF FocalLengthIn35mmFilm), `SubjectDistance`, `SubjectDistanceRange`, `LensModel`, `DigitalZoomRatio` **[S:exiftool_exif_tags]**; Apple MakerNotes `CameraType` (front = 6), `AFMeasuredDepth`, `FocusDistanceRange`, `ImageCaptureType` (Portrait = 2) **[S:exiftool_apple_tags]**. EXIF SubjectDistance is optional and invalid after post-processing **[S:merkle_2022]**.
* Front-camera mirroring depends on a user setting **[S:apple_selfie_mirror]**; MediaPipe L/R blendshapes swap on mirrored input **[S:mediapipe_face_landmarker_docs]**.
* Computational photography: multi-frame HDR + local tone mapping **[S:hasinoff_2016]**; synthetic portrait-mode blur **[S:wadhwa_2018]**; face retouching defaults vary (Google turned it off by default in 2020) **[S:google_2020_retouching]**; ≥ 32 beautification apps assessed in one study **[S:rathgeb_2020_prnu]**.
* Off-axis rectilinear stretch `1/cos β`: +1.6 % (10°), +6.8 % (20°), +16 % (30°), +33 % (40°) **[DERIVED]**.

### 0.3 MediaPipe facts that constrain the design
* Face Landmarker: 478 landmarks, 52 blendshape scores (locally verified: `_neutral` + 51 ARKit names), optional 4×4 facial transformation matrix; landmark input 256×256 **[S:mediapipe_face_landmarker_docs]**.
* Face Mesh V2: crop with 25 % margin → 256×256; z relative and from synthetic data; IOD-normalised 2D MAE 2.62 % tracking / 3.24 % single-image; out of scope > 80° rotation, > 8° crop inclination, < 50 % visible, faces not rescalable to 192×192 **[S:mediapipe_facemesh_v2_card]** → ≈ 1.7–2.0 mm mean error per landmark regardless of camera resolution **[DERIVED]**.
* Blendshape V2: MAD ≈ 0.2 on high-activation items **[S:mediapipe_blendshape_v2_card]**.
* Geometry pipeline assumes a **virtual camera with 63° vertical FOV** and fits the canonical face by Procrustes **[S:mediapipe_geometry_source]** → the transformation-matrix translation is not a metric distance for real cameras; pose must be re-solved with real intrinsics.

### 0.4 Absolute scale (iris)
* White-to-white/HVID: 11.71 ± 0.42 mm (n = 390) **[S:rufer_2005]**; 11.80 mm, ±2 SD 10.8–12.8 (n = 4787) **[S:hashemi_2015]**; 11.69 ± 0.46 mm (39,986 eyes) **[S:wei_2021]**; method offsets ≈ 0.2 mm **[S:venkataraman_2010]**; 11.95 ± 0.39 mm (Saudi, n = 82) **[S:alotaibi_2025]**. MediaPipe: 11.7 ± 0.5 mm; depth error 4.3 % mean (SD 2.4 %), 4.8 % with glasses **[S:mediapipe_iris_blog]**; related MediaPipe pupil/iris tracking paper **[S:ablavatski_2020]**. HVID-scaled facial distances: MAPE 2.9 % horizontal / 4.3 % vertical **[S:pirayesh_2023]**.
* Iris distance error ≈ 4–5 % (1 SD) with full-res limbus fit and EXIF focal; ≈ 7 % if measured on MediaPipe's 256-px crop **[DERIVED; TBV]**.

### 0.5 Pose
* Clinical rig precision: yaw SD 1.4–2.4°, pitch 2.4–3.2°, roll 2.0–3.4° **[S:zheng_2025]**.
* Pitch, empirical: brow-peak height 24.2 mm → 20.5 (15° down) / 27.7 (15° up); intercanthal height 2.55 → 4.39 / 0.13 mm; vertical aperture 10.6 → 10.9 / 8.92 mm; downward tilt rated more attractive (ρ ≈ 0.90) **[S:vaca_2022]**. Simulation agrees in direction/magnitude for the rigid part (brow height −17 % / +10 %; canthal tilt +3.3° / −3.4°) **[DERIVED]**.
* Pitch changes perceived femininity/masculinity and attractiveness **[S:burke_sulikowski_2010]** and dominance/emotion **[S:mignault_chaudhuri_2003]**.
* Yaw: midline-referenced asymmetry ≈ 4.5 pp per degree (outline-based), 1.73 mm/° (outline) vs 0.35 mm/° (inner canthi vs nasion) **[DERIVED]**.
* FH vs true horizontal in NHP: −7.1° to +5.6° (mean −1.2°, n = 200) **[S:wozniak_2012]**; NHO repeatability 0.1–2.9° **[S:lundstrom_1995]**; FH alignment via viewfinder grid; neck extension creates a "photographic neck lift" **[S:wolfe_2020]**.

### 0.6 Expression, lighting, integrity, clinical protocols
* Smiling: alar base 34.3 → 39.1 mm (+4.83 mm) **[S:parra_2019]**; forehead and nasal dorsum most stable, alar lobules least **[S:mai_2023]**; blendshape semantics **[S:apple_arkit_blendshapes]**, FACS **[S:ekman_friesen_1978]**.
* Lighting: lighting direction affects perceived facial surface shape **[S:hill_bruce_1996]**; casual portraits often have harsh shadows **[S:zhang_2020_shadow]**; clinical lighting = two diffuse lights at 45°, slightly above, 5500 K; texture revealed by ≈ 135° side/back light **[S:prantl_2017]**; SH lighting models **[S:ramamoorthi_2001][S:basri_jacobs_2003][S:johnson_farid_2007]**; camera colour rendering differs, grey-card balancing **[S:galdino_2001]**; skin colour affects perceived health **[S:stephen_2009_color][S:stephen_2009_blood]**.
* Integrity: VoL **[S:pech_pacheco_2000]**, focus operators **[S:pertuz_2013]**, edge width **[S:marziliano_2004]**, re-blur **[S:crete_2007]**, CPBD **[S:narvekar_2011]**; JPEG blockiness **[S:wang_bovik_evans_2000][S:wang_sheikh_bovik_2002]**; JPEG ghosts **[S:farid_2009]**; resampling **[S:popescu_farid_2005]**; liquify detection (humans 53.5 %) **[S:wang_2019_photoshop]**; retouching detection and compression effects **[S:rathgeb_2020_prnu][S:rathgeb_2021_compression][S:srock_2025]**; face-image-quality measures and IED requirements **[S:ofiq][S:merkle_2022]**.
* Clinical photography: camera on tripod, level, ≈ 1.5 m; 3-light or 2-light diffuse lighting; plain background; rotate whole body for obliques/laterals; remove makeup/jewellery; hair back **[S:thornton_2024][S:prantl_2017]**; 5 standard views (frontal, ±45°, ±90°) **[S:zheng_2025]**; ≥ 3 ft from camera, ≥ 1 ft from background **[S:wolfe_2020]**; prefer optical telephoto over digital zoom; minimum focus ≈ 8–12 cm **[S:zoltie_2022]**; smartphone + 58 mm telephoto add-on judged comparable to DSLR **[S:thornton_2024]**; smartphone-specific review incl. caution with portrait-mode edits **[S:fakhro_2025]**; dermatology imaging standards require scale and colour calibration **[S:finnane_2017]**. Older craniofacial/facial-plastic standards exist **[S:ettorre_2006][S:archibald_2010]** (not read in full; no values taken).

---

## Part (a) — Catalogue of detectable issues

Conventions: **Reliability class** R = reliable detection (validated or directly measured quantity), M = moderate (model-based estimate with known error), S = suspicious indicator (heuristic; never blocks analysis alone, never changes numbers silently). Regions: F = forehead/hairline, B = brows, E = eyes/periorbital, N = nose, Mi = midface/cheeks, L = lips/mouth, C = chin, J = jaw/face outline, Sk = skin. Measurement types refer to Part (d) rows M1–M11.

| ID | Issue | Detection method | Evidence / initial threshold | Class | Affects |
|---|---|---|---|---|---|
| I01 | Short camera distance (perspective) | D̂ from iris (eq. 8) with `f_px` from EXIF/intrinsics; fallback: face-width-in-frame + shape-based perspective cue | Bias ≈ Δ/D (Δ ≈ 79 mm): **warn D < 1.2 m, retake-recommended D < 0.7 m, geometry withheld D < 0.4 m** unless corrected **[DERIVED; TBC]**; ISO 0.7–4 m **[S:merkle_2022]** | R with EXIF; M without (< 0.5 m), S without (> 1 m) | N, Mi, J, E; M2, M4, M5, M6, M8, M9 |
| I02 | Unknown or invalid intrinsics (no EXIF, cropped/resized, screenshot) | EXIF missing; image size ≠ device native sizes; `DigitalZoomRatio` ≠ 1; aspect ratio non-standard | — | R (metadata state) | all metric/absolute; distance-dependent corrections |
| I03 | Face off-centre in a wide-angle frame | field angle β of face centre from principal point (needs `f_px`) | stretch `1/cos β`; **warn β > 10° (≥ 1.6 %), withhold geometry β > 20° (≥ 6.8 %)** **[DERIVED; TBC]** | R with intrinsics, M otherwise (use f35 prior 24 mm) | J, M1–M3, M8, M9 |
| I04 | Residual lens distortion / undisclosed face-aware warp | ultra-wide `LensModel`; straight-line curvature in background (line detection); known device class | Shih-type warps exist on phones **[S:shih_2019][S:tan_2021]**; magnitude per device **[TBV]** | S | J, M2, M3, M8 |
| I05 | Yaw | pose re-solved by PnP with real intrinsics; viewing-direction yaw (formulas.md §4.5) | Frontal: **pass ≤ 3°, warn ≤ 8°, withhold frontal measures > 15°**; asymmetry: requires yaw-compensation and σ_ψ propagation **[DERIVED; TBC]** | R (accuracy of MediaPipe-based yaw **[TBV]**) | M2, M3 (critical), M6, M8, M9 |
| I06 | Pitch / camera above or below eye level | viewing-direction pitch relative to the canonical frame + calibrated FH offset; camera elevation if device IMU/known setup | Frontal: **pass ≤ 3°, warn ≤ 8°, withhold vertical measures > 15°** **[DERIVED; TBC]**; per-person FH offset σ ≈ 3–4° **[TBV]** (FH vs NHP range −7.1…+5.6° **[S:wozniak_2012]**) | R for relative pitch; M for absolute (FH-referenced) | F, B, E, N, L, C; M4, M5, M6, M7 |
| I07 | Roll | eye-centre line angle | removed exactly in 2D **[DERIVED]**; **warn > 5°** (MediaPipe crop tolerance 8° **[S:mediapipe_facemesh_v2_card]**) | R | M3, M5 only if not de-rolled |
| I08 | Smile / lip-corner pull | blendshapes `mouthSmileL/R`, `cheekSquintL/R` (5-frame median for video) | **invalidate L/N/Mi measures if smile > 0.3** **[TBC]**; alar +14 % on smiling **[S:parra_2019]**; blendshape MAD ≈ 0.2 **[S:mediapipe_blendshape_v2_card]** | R for clear smiles, M for subtle | L, N, Mi, E, J; M1, M2, M4, M6, M8 |
| I09 | Mouth/jaw open | `jawOpen`, `mouthClose`, lip-gap landmarks (13–14) | **invalidate lower-face vertical measures if jawOpen > 0.15 or lip gap > 2 % of face height** **[TBC]** | R | L, C, J; M4, M7, M8 |
| I10 | Squint / blink / partial lid closure | `eyeSquintL/R`, `eyeBlinkL/R`; lid-landmark aperture vs per-person baseline | **invalidate eye-shape measures if blink > 0.35 or squint > 0.4** **[TBC]** | R | E; M5, M6; iris scale |
| I11 | Brow raise / frown | `browInnerUp`, `browOuterUpL/R`, `browDownL/R` | **invalidate brow/upper-third measures if > 0.3** **[TBC]** | M | B, F, E; M4, M5 |
| I12 | Gaze not at camera | `eyeLook*` blendshapes, iris position within eye | **warn if any eyeLook* > 0.4** **[TBC]**; gaze–lid coupling **[S:vaca_2022]** | M | E (lid position, scleral show), iris scale |
| I13 | Unilateral expression (smirk, wink) | L/R blendshape difference | **flag if \|L − R\| > 0.25** **[TBC]** | M | M3 (asymmetry) |
| I14 | Occlusion: hair over forehead/brows/ears/jaw | face-parsing/hair segmentation (e.g., MediaPipe selfie multiclass or face-parsing model) on landmark neighbourhoods | **landmark region occluded > 20 % → measurement withheld** **[TBC]** | R for large, S for thin strands | F, B, J |
| I15 | Occlusion: glasses | eyewear segmentation / frame edge detection around eyes | withhold canthal/eye measures when frame crosses canthi; lenses alter apparent eye size and iris scale **[S:mediapipe_iris_blog]** (4.8 % vs 4.3 % depth error) | R | E, B; iris |
| I16 | Occlusion: hand, phone (mirror selfie), mask, beard | segmentation; landmark visibility; beard → jaw outline unreliable | **withhold J measures with beard covering outline** **[TBC]** | R / M (beard) | J, C, L |
| I17 | Low resolution | IED in pixels (eye centres) | **hard min IED ≥ 53 px (192-px crop limit), min 90 px (ISO), preferred ≥ 180 px** **[S:mediapipe_facemesh_v2_card][S:merkle_2022]; [DERIVED]** | R | all; skin texture needs more (pixels/mm, see I27) |
| I18 | Defocus / motion blur | VoL on IED-normalised face crop **[S:pech_pacheco_2000]**; edge-width/CPBD **[S:narvekar_2011]**; OFIQ sharpness **[S:ofiq]**; landmark speed × exposure (video) | relative ranking within burst: R; absolute threshold **[TBC]** | R (relative), M (absolute) | M6, M8, M10, iris |
| I19 | JPEG compression | quant-table quality (original JPEG), blockiness **[S:wang_bovik_evans_2000]**, OFIQ CompressionArtifacts **[S:ofiq]** | **skin texture withheld if est. quality < 80 or blockiness > τ** **[TBC]** | R (strong), M (mild) | Sk; M10, M11; weak effect on landmarks **[TBV]** |
| I20 | Upscaled / resampled image | resampling spectral peaks **[S:popescu_farid_2005]**; effective-resolution estimate (high-frequency energy vs nominal) | — **[TBC]** | S | M10; landmark precision |
| I21 | Noise / low light | noise estimate in flat skin/background; EXIF ISO/exposure | **[TBC]** | M | M10, M11, blur |
| I22 | Exposure clipping / under-exposure | % skin pixels at 0/255 per channel; skin median luminance; OFIQ Under/OverExposure **[S:ofiq]** | **warn clipped skin > 1 %; withhold colour/texture > 5 %** **[TBC]** | R | Sk, contour shading |
| I23 | Directional / harsh lighting | SH fit on mesh normals (formulas.md §9); L/R cheek luminance ratio; cast-shadow detection | **warn L/R cheek ratio outside [0.67, 1.5] (linear)** **[TBC]** | M | Mi, J (perceived contour), Sk; landmarks near shadows **[TBV]** |
| I24 | Colour cast / mixed lighting / WB | skin chromaticity vs population range; sclera chromaticity (weak); grey card if present | colour measures withheld without reference **[policy]** | S without reference, R with grey card | Sk colour (M11) |
| I25 | Beauty filter / skin smoothing | skin vs non-skin high-frequency energy ratio; noise-texture loss on skin; software/app metadata; learned detector (optional) **[S:rathgeb_2020_prnu][S:srock_2025]** | **[TBC]**; compression erases traces **[S:rathgeb_2021_compression]** | S | Sk (M10, M11); eye/face size if combined with warps |
| I26 | Geometric warp (liquify, face slimming, eye enlargement) | warp-detector CNN **[S:wang_2019_photoshop]** (generalisation TBV); bent background lines near outline; 3D-fit residual pattern; iris/eye-size outliers vs user's other photos | **[TBC]** | S | all geometry |
| I27 | Insufficient pixels per mm for skin texture | px/mm = `f_px / D` (or IED_px / 63 mm) | **skin texture needs ≥ 10 px/mm** **[TBC — placeholder, to be set with skin-analysis team]** | R | M10 |
| I28 | Portrait-mode synthetic blur | Apple `ImageCaptureType` = Portrait **[S:exiftool_apple_tags]**; depth-dependent blur at hair/ear/jaw boundary | — | R (metadata) / S (visual) | J outline, ears, hairline |
| I29 | Mirrored image | front-camera EXIF + unknown mirror setting; reversed text in background | ask user before any L/R statement | S | all L/R-specific outputs |
| I30 | Posture: neck extension/protrusion, shoulders rotated | profile/oblique: cervicomental geometry; frontal: shoulder line vs face roll, head translation | "photographic neck lift" **[S:wolfe_2020]**; **[TBC]** | M | J, C, submental; M7, M8 |
| I31 | Multiple faces / face too large (cropped) | detector count; landmarks at image border | OFIQ SingleFacePresent, CropOfTheFaceImage **[S:ofiq]** | R | all |
| I32 | Makeup (contour/highlight, eyeliner) | colour/edge statistics, user declaration | — | S | Sk, shading-based contour, eye shape perception |
| I33 | HDR / heavy local tone mapping | Apple `HDRImageType` **[S:exiftool_apple_tags]**; local-contrast statistics | — | S | shading-based lighting estimate, M10, M11 |

---

## Part (b) — Corrections worth trying, validity limits, enablement status

Status: **ENABLE** = mathematically exact or low-risk, can ship after unit tests; **VALIDATE** = must pass the listed validation experiment (Part g) before it changes any user-facing number; **RESEARCH** = prototype only; **NEVER** = do not use for measurement.

| ID | Correction | Method | Expected validity limits | Status |
|---|---|---|---|---|
| C01 | De-roll | rotate landmark coordinates so the eye-centre line is horizontal (formulas.md §4.4) | exact for in-plane roll; does not fix gravity-referenced measures | ENABLE |
| C02 | Intrinsics from EXIF | `f_px = f35·√(W²+H²)/43.27`; principal point = image centre | valid only for un-cropped, un-resized originals; ±2 % focal rounding **[DERIVED]** | ENABLE (with I02 checks) |
| C03 | Pose re-solve with real intrinsics + viewing-direction pose | PnP (e.g., EPnP + LM refinement) of MediaPipe 2D landmarks against canonical mesh / per-person fit, using C02; compute `v = Rᵀ(−t/‖t‖)` | replaces MediaPipe's 63° virtual-camera pose **[S:mediapipe_geometry_source]**; accuracy **[TBV, V2]** | VALIDATE (V2) |
| C04 | Iris-based distance and scale | full-res limbus ellipse fit (major axis), H = 11.7 ± 0.45 mm, eq. 8–9 | ≈ 4–5 % (1 SD) **[DERIVED]**; fails with squint, heavy lids, cosmetic lenses, eye disease **[S:mediapipe_iris_blog]** | VALIDATE (V4) |
| C05 | Analytic perspective correction of ratios | multiply ratio by `(D̂+δ1)/(D̂+δ2)` with δ from per-person 3D fit or population prior; residual eq. 4 | first-order; residual ≈ ±3.8 % (0.3 m), ±2.3 % (0.5 m), ±1.1 % (1 m) **[DERIVED]**; outline silhouette bias not modelled → do not apply to outline-based widths below 1 m | VALIDATE (V1); restrict to D ≥ 0.5 m initially |
| C06 | Pitch correction of vertical ratios | re-project per-person (or canonical) 3D landmarks to θ = 0 using C03 pitch; or first-order `δL/L ≈ −(Δz/L)θ` | only |θ| ≤ 10°; cannot correct gaze–lid coupling **[S:vaca_2022]** (eye aperture, MRD2, scleral show); absolute pitch reference (FH) uncertain by a few degrees **[TBV]** | VALIDATE (V2) |
| C07 | Yaw correction | same as C06 for horizontal measures; asymmetry only with depth-matched pairs, reported in mm or % face width | |ψ| ≤ 10°; outline-based asymmetry not correctable to useful precision (needs σ_ψ < 0.5°) **[DERIVED]** | VALIDATE (V2) |
| C08 | Off-axis (field-angle) correction | with intrinsics: re-project landmarks onto a virtual image plane perpendicular to the line of sight (rotate rays by β) | exact for pinhole; invalid if a face-aware warp was applied (I04) | VALIDATE (V5) |
| C09 | Lens undistortion | apply device calibration (AVCameraCalibrationData lookup tables **[S:apple_avcameracalibrationdata]**) when delivered; otherwise none | only when calibration data accompany the frame | ENABLE where data available |
| C10 | Multi-frame averaging (video/burst) | median of landmark sets over frames passing gates, pose-normalised (C03) | reduces uncorrelated noise only; MediaPipe tracking 2.62 % vs single 3.24 % **[S:mediapipe_facemesh_v2_card]**; inter-frame correlation **[TBV]** | VALIDATE (V3) |
| C11 | Per-person 3D shape from multi-view (head-turn video + stills) | bundle adjustment of a 3DMM/mesh with per-frame pose & shared intrinsics (SfM-style **[S:schonberger_2016]**), rigid regions only (forehead, nasal dorsum **[S:mai_2023]**), iris scale; learned metric reconstruction (e.g., MICA **[S:zielonka_2022]**) as a prior/baseline | breaks the single-image shape/distance ambiguity **[S:bas_smith_2019]**; accuracy **[TBV]** | RESEARCH → VALIDATE (V9) |
| C12 | White balance | grey-card or colour-chart reference in frame | without reference: none | ENABLE with reference only |
| C13 | Exposure/lighting normalisation (relighting) | SH-based shading removal, display only | never feed into scores | DISPLAY ONLY |
| C14 | Generative undistortion / re-posing / relighting (Zhao 2019, DisCO, SUPER, Zhang 2020) | — | hallucinates content **[S:zhao_2019][S:disco_2024]** | NEVER for measurement (optional illustration, labelled) |
| C15 | Beauty-filter / warp "undo" | — | detection is only suspicious-indicator grade; Wang et al. partial undo is domain-specific **[S:wang_2019_photoshop]** | NEVER (ask for original instead) |

### b.2 Image-processing policy: which analyses use original vs normalised images
| Analysis | Input | Allowed normalisation | Not allowed |
|---|---|---|---|
| Landmarks, ratios, angles (geometry) | original pixels after EXIF orientation; full resolution for refinement | coordinate-level de-roll (C01), coordinate-level off-axis/perspective/pose corrections (C05–C08) with propagated σ | pixel warps, generative undistortion/relighting (C14), beauty "undo" (C15), sharpening/denoising |
| Iris scale (C04) | original full-res eye crops | sub-pixel edge detection / ellipse fit | upscaled or denoised crops |
| Lighting estimation (I23) | original pixels, linearised (inverse sRGB/HLG transfer) | masking of highlights/shadows | white-balance or tone changes before the fit |
| Skin colour (M11) | original pixels + in-frame reference (grey card) | white balance from the reference (C12) | colour scoring without a reference (report "not assessed") |
| Skin texture (M10) | original resolution, same lighting class across compared photos | resampling to a common px/mm for comparison only | app-side denoise/sharpen; comparing different lighting classes |
| Display to user | any | relit/normalised/undistorted renderings, labelled "illustration" | feeding illustrations back into scores |

Other scale cues (for absolute mm, all depth-limited like the iris): a card of known size held in the facial plane (e.g., an ID-1 card, ISO/IEC 7810 — standard not accessed here, verify dimensions), embedded depth maps from Portrait/TrueDepth captures (AVDepthData family **[S:apple_avcameracalibrationdata]**) **[TBV]**. Do **not** use inter-eye distance (the 60–65 mm assumption used in face-image-quality work **[S:merkle_2022]**) as a scale for an aesthetics app — it is itself a facial measurement.

---

## Part (c) — Uncertainty model

### c.1 Output contract (per measurement)
```
{ "measure_id": "...", "value": x, "unit": "ratio|deg|mm|%",
  "sigma": s, "interval95": [lo, hi],
  "bias_applied": b,                # correction applied (C05–C08), 0 if none
  "bias_unremoved": u,              # estimated but NOT corrected (reported, and added to sigma)
  "validity": "valid|degraded|withheld",
  "grade": "A|B|C|withheld",
  "drivers": [ {"factor": "pitch", "contribution": s_k}, ... ],   # top contributors, for retake guidance
  "flags": ["I08","I25", ...] }
```

### c.2 Variance budget
For a measurement m computed from landmarks:

```
σ_m² = σ_lmk,m²  +  Σ_k ( S_m,k · σ_k )²  +  u_m²                                   (c-1)
```

1. **Landmark noise** `σ_lmk,m`: per-landmark, per-axis σ_L = 0.80 × MAE × IOD (MAE = 3.24 % single image, 2.62 % tracking **[S:mediapipe_facemesh_v2_card]**; 0.80 = 1/√(π/2) for a 2D Gaussian **[DERIVED]**). Propagate through m by first-order (Jacobian) or Monte Carlo over landmark perturbations (preferred; 200 draws). Resolution inflation when IED_px < 70: multiply σ_L by 70/IED_px **[DERIVED heuristic; TBC]**. Multi-frame: `σ_N² = σ_1² (ρ + (1−ρ)/N)`, ρ = inter-frame error correlation (default 0.5 until measured **[TBC, V3]**). Per-region MAE differs (contour landmarks expected worse) **[TBV, V3]** — replace the global MAE by measured per-landmark σ once V3 is done.
2. **Factor terms** `S_m,k · σ_k`: S_m,k = ∂m/∂F_k, the sensitivity of measure m to factor k ∈ {yaw, pitch, roll, 1/D, field angle β, face-depth Δ}. Compute S numerically for the *actual* configuration by re-projecting the fitted 3D face (canonical or per-person) with each parameter perturbed (central differences) — this automatically reproduces the tables in Part (d) for that person. σ_k is the uncertainty of the factor **after** any correction:
   * yaw/pitch (relative to camera): σ = 2° default **[TBC, V2]**; pitch relative to FH: add 3–4° reference uncertainty **[TBV]** for FH-referenced statements.
   * distance: 4–5 % with iris + EXIF; 10 % iris without EXIF but with device prior; 25–30 % shape-only at D < 0.5 m; "unknown" otherwise → use the prior D ~ U(0.25, 0.8) m for selfies (front camera) **[DERIVED; TBC]**.
   * face-depth Δ: σ = 8 mm (population prior) **[TBV]**; 3 mm with a multi-view per-person fit **[TBV, V9]**.
   * field angle β: from intrinsics (small) or ±5° without **[TBC]**.
3. **Unremoved bias** `u_m`: when a bias is estimated but not corrected (status VALIDATE not yet passed, or outside correction limits), report it and add it in quadrature (conservative). Example: selfie at 0.35 m, correction disabled → nose:face ratio flagged "+21 % ± 4 % biased", u = 0.21·m.
4. **Expression**: no continuous inflation; validity gates (Part a, I08–I13). Between "pass" and "invalid" thresholds, inflate σ by factor `1 + 2·(score − pass)/(invalid − pass)` **[TBC]**.
5. **Suspicious indicators** (I04, I20, I25, I26, I29, I32, I33): unknown magnitude → never add a number; instead downgrade grade by one level for affected measurement types and attach the flag; skin measures withheld when I25 fires.

### c.3 Grades
Tolerance τ_m per measurement comes from the science team (T2) as the smallest difference that matters (e.g., a "category boundary" width) **[TBV]**. Grade A: σ_m ≤ τ_m/2; B: ≤ τ_m; C: ≤ 2τ_m (shown with caution and the top drivers); withheld: > 2τ_m or any hard validity gate failed. The UI shows the interval, the grade and the top 2 drivers ("uncertain mainly because: head tilted 6° chin-down; camera 40 cm away").

### c.4 Worked example **[DERIVED]**
Front-camera selfie, f35 ≈ 23 mm (EXIF), iris → D̂ = 0.40 m ± 4.5 %, pitch 6° chin-down ± 2°, yaw 2° ± 2°, IED ≈ 375 px, neutral.
* Nose:face width ratio: perspective bias +18.8 % (Table P1) — if C05 enabled: corrected, residual (eq. 4) ≈ 3 %; landmark term ≈ 7 % (alar width σ ≈ 2.3 mm / 33 mm, single image); pitch/yaw terms < 0.5 % → σ ≈ 7.6 % → likely grade C → retake guidance "distance" + "use burst/video".
* Lower third / total: perspective −1.5 %, pitch 6° → ≈ −2.5 % (both correctable); σ_pitch 2° → 0.8 %; landmark term ≈ 2.7 % (shared chin landmark taken into account) → σ ≈ 2.9 %.
* Canthal tilt: pitch 6° → +1.3° (correctable), σ_pitch 2° → 0.45°; landmark term ≈ 4–5° from one image if eye-corner errors were independent (eye width ≈ 26 mm) — likely smaller because neighbouring landmark errors are correlated **[TBV, V3]**; plus gaze–lid effects (not correctable) → single-image canthal tilt is probably grade C; use burst/video averaging.
* Half-face asymmetry (outline-based): σ_yaw 2° → ±9 pp → withheld.

---

## Part (d) — Measurement-sensitivity matrix

Magnitudes are from the canonical-mesh simulation unless marked **[S:…]**; direction conventions: "chin-down" = positive pitch; "+" = measure increases. Pose values are at 1.5 m; distance values are versus orthographic. All entries **[DERIVED]** unless sourced; all need confirmation in V1/V2 **[TBV]**.

Rows (generic measurement types):
* **M1** frontal horizontal ratios of symmetric widths at similar depth (intercanthal/biocular, mouth/alar, alar/intercanthal)
* **M2** frontal horizontal ratios mixing depths (nose/face width, jaw/face width, face width/height, fWHR)
* **M3** frontal midline/asymmetry measures
* **M4** frontal vertical ratios (facial thirds, nose length/face height, chin height, lip heights)
* **M5** frontal angles (canthal tilt, brow slope, frontal jaw-contour angle)
* **M6** eye shape/aperture (eye aspect, MRD1/MRD2, scleral show)
* **M7** profile angles/projections (nasolabial, nasofrontal, mentolabial, chin projection, gonial angle)
* **M8** curvature/contour (jawline, cheek contour, silhouette)
* **M9** areas (eye, lip, face-region area ratios)
* **M10** skin texture (pores, fine lines, smoothness)
* **M11** skin colour/tone/evenness

| | Yaw | Pitch | Roll | Distance / perspective | Lens distortion & off-axis | Lighting | Expression | Occlusion | Resolution | Compression |
|---|---|---|---|---|---|---|---|---|---|---|
| **M1** | first-order invariant; ≤ 0.6 % at 15°; far-eye foreshortening/nasal-bridge occlusion > 20° [TBV] | ≈ 0 (≤ 0.5 % at 15°) | 0 after de-roll | small: intercanthal/biocular +1.7 %, mouth/alar −3.5 % at 0.3 m | uniform horizontal stretch cancels; off-axis gradient small for centred face | low (landmarks robust) [TBV] | **smile invalidates mouth/alar ratios (alar +14 % [S:parra_2019])** | glasses frames over canthi → invalid | floor σ ≈ 5–7 % for 33–37 mm features per image | mild [TBV] |
| **M2** | fixed points invariant but silhouette shifts (outline narrows on far side) [TBV]; fWHR −3.2 % at 15° | fWHR +7 % (15° chin-up); face W/H +3–4.5 % at ±15°; jaw/face ±1.1 % | 0 after de-roll | **strong: nose/face +25 %, fWHR −20 %, face W/H −17 %, jaw/face +4.7 % at 0.3 m; +5 %, −5 %, −4 %, +1.1 % at 1.5 m**; extra silhouette narrowing < 1 m [TBV]; fWHR smaller when close [S:bryan_2012] | **off-axis +1.6/6.8/16 % at 10/20/30°** for width/height | shadowed jaw/outline lowers contour accuracy [TBV] | smile widens lower face; jawOpen changes jaw W/H | hair over temples/outline, beard over jaw → invalid | outline landmarks worst region [TBV] | mild |
| **M3** | **critical: 4.5 pp/° (outline-referenced); 1.73 mm/° outline, 0.35 mm/° canthi-vs-nasion** | small for bilateral pairs (symmetric) | 0.8 pp/° if not de-rolled | symmetric if centred; camera lateral offset = yaw | off-centre face → L/R magnification gradient [DERIVED; TBV] | one-sided shadow can bias landmarks on dark side [TBV] | unilateral expressions invalid (I13) | any unilateral occlusion invalid | floor ≈ 1.9–2.3 mm per distance → ±1.2–1.5 % of face width | — |
| **M4** | < 0.1 % at 15° | **strong: lower third ∓2.7 %/5°, ∓8.3 % at 15°; upper third ±6.7 %, middle third ±5.0 %; nose length/face h ±2.1–2.4 %; chin h ∓2.4–2.7 % (1.5 m sim; orthographic values are ~25–35 % smaller, e.g. lower third ∓6.3 % — review wave 1 correction)** | 0 after de-roll | middle third +3.8 %, nose length/face h +4.9 %, lower third −1.9 % at 0.3 m | vertical off-axis stretch 1/cos β | — | **jawOpen invalidates lower third; brow raise moves brow-based boundaries; smile alters lip heights** | bangs hide hairline → upper third invalid (MediaPipe has no hairline landmark) | floor σ ≈ 2–3 % per ratio | — |
| **M5** | canthal tilt ≤ 0.2° at 15° | **canthal tilt ±1.1° per 5° (sim); empirically ≈ +3.5°/−4.6° at 15° down/up [S:vaca_2022]**; brow slope changes | ±1°/° if not de-rolled (one eye +, other −) | canthal tilt −1° at 0.3 m | small for centred face | — | squint/smile (cheek raise) moves lower lid/lateral canthus [TBV]; brow raise changes brow angles | glasses frames | floor ≈ ±4–5° for canthal tilt from one image if eye-corner errors independent [DERIVED: 2.3 mm / 26 mm]; correlated errors reduce this [TBV, V3] | — |
| **M6** | far eye aspect +10 %, near −2 % at 15° | geometric −7.5 % at 15° chin-down; **physiological gaze–lid coupling: aperture −16 % at 15° chin-up [S:vaca_2022]** | 0 | eye aspect +4.5 % at 0.3 m | small | squinting in bright light (I10) | **blink/squint/smile invalid** | glasses (lens magnification), lashes/makeup | **floor ≈ ±20 % for 10 mm aperture per image** | mild |
| **M7** | requires |ψ| ∈ [85°, 95°] for true profile; deviation is second-order for sagittal angles [DERIVED; TBV] | angles referenced to true horizontal/vertical shift 1:1 with pitch; angles between two facial lines invariant | intrinsic angles invariant | small (midline structures at similar depth); far-side features (ear) differ [TBV] | off-axis tilt of the profile if not centred | silhouette needs contrast with background | lip strain affects mentolabial angle; nasolabial angle ≈ unchanged smiling (104.6° vs 105.4° [S:parra_2019]) | hair over nasofrontal region; beard over chin/neck | silhouette sub-pixel needs ≥ IED-equivalent resolution [TBV] | mild |
| **M8** | silhouette slides over the surface [TBV] | jaw/neck contour changes; neck extension "photographic neck lift" [S:wolfe_2020] | 0 after de-roll | silhouette moves forward at close range, ears disappear [S:burgos_artizzu_2014][S:zhao_2019] | off-axis stretch, phone face warps [S:shih_2019] | **perceived contour strongly lighting-dependent [S:hill_bruce_1996]**; landmarks less so | smile/jawOpen change cheek & jaw contours | hair, beard, collar | contour detail needs resolution | edge ringing [TBV] |
| **M9** | cos ψ on width (≈ −3.4 % at 15°) | cos θ on height | 0 | roughly twice the linear bias for depth-mixed regions [DERIVED] | 1/cos β (radial) | — | strongly expression-dependent (eye/lip areas) | occlusion invalidates | area floor ≈ 2× relative linear floor | — |
| **M10** | foreshortening at oblique angles reduces px/mm | small | 0 | px/mm ∝ f/D (resolution, not shape) | edge softness of wide lenses [TBV] | **dominant: side/back light reveals texture, diffuse frontal hides it [S:prantl_2017]**; HDR tone mapping [S:hasinoff_2016] | wrinkles depend on expression (smile lines, frown lines) | hair, makeup | **dominant: px/mm (I27)** | **dominant: compression erases texture; beauty filters (I25)** |
| **M11** | angle-dependent shading/specularity | same | 0 | — | vignetting/colour shading at edges [TBV] | **dominant: illuminant colour, WB, exposure [S:galdino_2001]** | flushing [TBV] | makeup | — | chroma subsampling [TBV] |

---

## Part (e) — Retake-guidance rule set

### e.1 Principles
1. Every message has three parts, visually separated: **"Measured in this photo"** (what we estimated, with uncertainty and the consequence for specific measurements) → **"Do this"** (one concrete action with direction and amount) → **"Target setup"** (the standard we are steering towards). Never present a target as if it had been measured.
2. Show at most **3** instructions per retake, ordered by priority score = severity weight × number of user-relevant measurements invalidated or downgraded.
3. Directions are subject-centric ("turn your nose toward your left shoulder"); on-screen arrows are rendered in preview coordinates with known mirroring.
4. Amounts are rounded to what users can act on (5° steps, 10 cm steps, "about a hand's width").
5. If a measurement can be shown with a degraded grade, say so ("We can still estimate X, but with ±Y").

### e.2 Priority classes
P0 blocks all analysis → P1 corrupts geometry broadly → P2 corrupts specific regions → P3 affects skin/colour only → P4 cosmetic/protocol.

### e.3 Rules
`{…}` = values filled from measurements. Thresholds as in Part (a) **[TBC]**.

| Rule | Trigger (measured) | Prio | Measured in this photo | Do this | Target setup |
|---|---|---|---|---|---|
| R01 no/multiple face | I31 | P0 | "No single, fully visible face found." | "Make sure only your face is in the frame, fully visible." | head + top of shoulders, centred |
| R02 too small | IED < 90 px (I17) | P0/P1 | "Your face is small in the image ({IED} px between the eyes; we need ≥ 180)." | "Zoom in with the 2x/3x camera — don't walk closer." | 1.5–2 m, 2x–5x lens, face ≈ 1/3–1/2 of frame height |
| R03 blur | I18 | P0/P1 | "The photo is blurred ({motion/focus})." | "Rest the phone on something stable, use the 3-s timer, add light, keep still." | tripod/shelf, timer, bright even light |
| R04 too close | D̂ < 0.7 m (I01) | P1 | "The camera was about {D̂} cm (±{σ}) from your face. At this distance your nose looks ≈ {bias}% wider relative to your face and your face ≈ {fwhr}% narrower than in a distant view." | "Place the phone 1.5–2 m away and use the 2x or 3x camera (or 1x and crop later)." | 1.5–2 m; rear camera 2x–5x |
| R05 camera below eye level | view-pitch ≥ +4° looking up (I06) | P1 | "The camera is looking up at you by about {θ}°. This lengthens the lower face/jaw and shortens the forehead in the photo." | "Raise the phone to eye level (lens level with your eyes); keep your chin neutral." | lens at eye height; ear canal and lower eye rim on one horizontal line (Frankfort) |
| R06 camera above / chin down | view-pitch ≥ +4° looking down (I06) | P1 | "The camera is looking down at you by about {θ}° (or your chin is lowered). This shortens your lower face and makes the outer eye corners look higher (≈ +{dtilt}°)." | "Lower the phone to eye level and lift your chin slightly." | as R05 |
| R07 yaw | |ψ| > 3° (I05) | P1 | "Your face is turned about {ψ}° toward your {left/right}." | "Turn your nose {direction} by about {ψ}° until both ears look equally visible." | facing the lens squarely |
| R08 roll | |φ| > 5° (I07) | P4 | "Your head is tilted {φ}° toward your {left/right} shoulder (we correct this automatically)." | "Level your head." | eyes level |
| R09 off-centre | β > 10° (I03) | P1 | "Your face is near the {edge} of a wide frame, where features are stretched ≈ {stretch}%." | "Centre your face in the frame." | face centre within the middle third of the frame |
| R10 front/ultra-wide lens | EXIF f35 ≤ 16 mm, or front camera with D̂ < 0.7 m | P1 | "This photo used the {ultra-wide/front} camera ({f35} mm-equivalent)." | "Switch to the back camera at 2x–3x." | rear 2x–5x |
| R11 smile | I08 | P2 | "Smile detected — mouth, nose width and cheek measurements are not valid in this photo." | "Relax your lips, teeth lightly together, no smile." | neutral expression |
| R12 mouth open | I09 | P2 | "Your mouth is slightly open — lower-face and jaw measurements are not valid." | "Close your lips gently." | as above |
| R13 squint/blink | I10 | P2 | "Your eyes are partly closed/squinting." | "Avoid direct sun or bright light in your eyes; open your eyes naturally; take a burst." | soft light from the front |
| R14 brows | I11 | P2 | "Eyebrows raised/frowning." | "Relax your forehead." | neutral |
| R15 gaze | I12 | P2 | "You are looking {down/away} instead of into the lens (common when watching the screen)." | "Look straight into the lens; use the timer or voice prompts." | gaze at lens |
| R16 hair occlusion | I14 | P2 | "Hair covers your {forehead/eyebrows/ears/jawline}." | "Pull your hair back (clip or band) so ears and hairline are visible." | hair off face |
| R17 glasses | I15 | P2 | "Glasses cover your eye corners and change how large your eyes appear." | "Remove glasses for these photos." | no glasses (optional extra shot with glasses) |
| R18 beard/hand/phone | I16 | P2 | "{object} covers your {region}." | "Keep hands/phone away from your face." (beard: "jawline measurements will be limited") | unobstructed face |
| R19 exposure | I22 | P2/P3 | "{x}% of your face is over/under-exposed." | "Face the light source; avoid a bright window behind you." | even, diffuse frontal light |
| R20 harsh/directional light | I23 | P3 (P2 for contour scores) | "Light comes mainly from your {left/right/above} (≈ {az}°), casting shadows that change how cheekbones and jaw look." | "Face a window, or add a second lamp on the other side at about 45°." | two diffuse sources at ±45°, slightly above eye level **[S:prantl_2017]** |
| R21 colour cast | I24 | P3 | "Mixed or coloured light — skin-colour analysis disabled." | "Use daylight only (turn off warm room lights), or hold a grey card." | single daylight-colour source |
| R22 compression/upscaled | I19/I20 | P3 | "This image is heavily compressed/upscaled (e.g., sent through a messaging app)." | "Share the original file (AirDrop/Files/export 'original')." | original camera file |
| R23 beauty filter suspected | I25 | P3 | "This photo may have skin smoothing or a beauty filter." | "Turn off beauty/retouch/filters; use standard Photo mode." | unprocessed photo |
| R24 warp suspected | I26 | P1 | "This photo may have been edited (reshaped)." | "Please use an unedited original photo." | original |
| R25 portrait mode | I28 | P2 | "Portrait mode blurs hair and jaw edges." | "Use standard Photo mode." | Photo mode |
| R26 mirrored? | I29 & L/R output requested | P4 | "We can't tell whether this selfie is mirrored." | "Tell us: is this mirrored?" | — |
| R27 posture | I30 | P2 | "Your neck is extended/pushed forward, which changes the jaw and neck outline." | "Sit or stand upright, shoulders relaxed, look straight ahead." | natural head position |
| R28 low skin resolution | I27 | P3 | "Not enough detail for skin analysis ({px/mm} px/mm)." | "Use the 3x–5x camera at 1.5 m, good light, hold still." | ≥ 10 px/mm [TBC] |

Combination rule: if R04 and R10 both fire, merge into one card: **"Measured: front camera, ~{D̂} cm away → nose appears ~{bias}% wider. Do: put the phone on a shelf/tripod at eye level 1.5–2 m away, switch to the back camera at 2x or 3x, set a 3-s timer, look into the lens."**

---

## Part (f) — Standardised capture protocols

### f.1 Home multi-view protocol (still photos)
Based on clinical standards **[S:thornton_2024][S:prantl_2017][S:zheng_2025][S:wolfe_2020][S:zoltie_2022]**, adapted for one person at home.

*Equipment*: phone with rear camera (2x–5x preferred; 1x + crop acceptable), tripod or stable shelf, timer/voice/remote shutter (or a helper), plain wall, daylight window or two similar lamps.

*Setup*
1. Stand or sit 1.5–2 m from the phone (camera–nose distance), ≥ 30 cm in front of a plain, uncluttered wall (≥ 1 ft **[S:wolfe_2020]**).
2. Lens at eye height; phone upright (portrait orientation), not tilted.
3. Light: face a window (no direct sun) or place two lamps left and right at ≈ 45°, slightly above eye level **[S:prantl_2017]**; no overhead-only light; no backlight.
4. Camera app: standard Photo mode; beauty/retouch/filters/portrait mode off; rear camera at 2x/3x/5x; tap to focus on the eyes; 3-s timer or burst.
5. Subject: hair tied back (ears, hairline and jawline visible), glasses off, no hat; for skin analysis: no makeup **[S:prantl_2017][S:thornton_2024]**; neutral expression (lips closed, teeth lightly together, relaxed brow); look into the lens; head level so that the top of the ear canal and the lower eye rim are on a horizontal line; shoulders relaxed, neck neither extended nor pushed forward **[S:wolfe_2020]**.
6. Frame: head and top of shoulders; face centred.

*Views* (rotate the whole body/chair, not just the head **[S:thornton_2024]**; floor tape marks at 45° and 90° as in the clinical rig **[S:zheng_2025]**):
| View | Target yaw | Acceptance (auto-check) [TBC] | Primary measurements |
|---|---|---|---|
| V1 Frontal (burst of 5) | 0° | |ψ|, |θ| ≤ 3°, |φ| ≤ 5° | M1–M6, M9–M11 |
| V2 Three-quarter left | +45° | 40–50° | cheek/jaw contour, nose dorsum, oblique views for 3D fit |
| V3 Three-quarter right | −45° | 40–50° | same |
| V4 Profile left | +90° | 85–95°, pitch ≤ 3° | M7 profile angles, chin projection, neck |
| V5 Profile right | −90° | 85–95° | M7, symmetry of profile |
| V6 (optional) Frontal smile | 0° | as V1 | dynamic smile measures only |
| V7 (optional) Frontal with glasses | 0° | as V1 | glasses-aware outputs |

*Optional video*: start at left profile, turn slowly to right profile over ≈ 12–18 s (≈ 10–15°/s) with neutral face, then a slow ±15° nod; camera fixed. Used for C10/C11 (averaging, per-person 3D, self-calibration). At 1/60 s exposure, ≤ 15°/s keeps head-motion blur ≈ ≤ 3 px for a front camera at 0.45 m and less at 1.5 m **[DERIVED, formulas.md §10]**.

*If the user can only take a handheld selfie*: arm fully extended, phone at eye level, front camera, centred, neutral; the app then reports perspective-biased measures as such (R04) and applies C05 only within validated limits.

### f.2 Live capture assistant (real-time)
Per-frame pipeline (≥ 15 fps target): MediaPipe landmarks/blendshapes → pose re-solve with intrinsics (if known) → IED, distance (iris), field angle → landmark speed (px/frame normalised to IED) → sharpness (VoL on IED-normalised crop; rank in last 2 s) → exposure stats on skin → occlusion masks (every N frames) → lighting estimate (every N frames).

State machine: `SETUP` (distance, framing, light) → `ALIGN` (pose for the current view) → `HOLD` (all gates satisfied for ≥ 0.5 s **[TBC]**) → `CAPTURE` (burst 5–10 frames at full resolution) → `VERIFY` (re-run gates on full-res frames; keep best 3) → next view.

Auto-capture gates (initial defaults **[TBC]**; hard limits from Part a):
| Gate | Frontal default | Oblique/profile default | Basis |
|---|---|---|---|
| single face, fully in frame | required | required | **[S:ofiq]** |
| IED (frontal) / face height (others) | ≥ 180 px preferred, ≥ 90 px hard | face height ≥ 400 px [TBC] | **[S:merkle_2022]; [DERIVED]** |
| camera–face distance | 1.2–2.5 m (warn < 1.2, block < 0.7) | same | **[DERIVED]** (nose:face bias ≈ 6.5–8 % at 1.2 m, ≈ 4–5 % at 2 m; confirm in V1) |
| field angle of face centre | ≤ 10° | ≤ 10° | **[DERIVED]** |
| yaw | |ψ| ≤ 2° | target ± 3° (45°), ± 3° (90°) | **[DERIVED]**, clinical SD 1.4–2.4° **[S:zheng_2025]** |
| pitch (vs user's calibrated neutral) | |θ| ≤ 2° | ≤ 3° | **[DERIVED]** |
| roll | ≤ 3° | ≤ 3° | **[S:mediapipe_facemesh_v2_card]** (8° crop tolerance) |
| expression | median over 5 frames: smile ≤ 0.2, jawOpen ≤ 0.1, blink ≤ 0.3, squint ≤ 0.3, brow* ≤ 0.25 | same | **[S:mediapipe_blendshape_v2_card]** MAD ≈ 0.2 → use medians |
| gaze | eyeLook* ≤ 0.3 | n/a for profile | **[TBC]** |
| stability | landmark speed ≤ 0.5 % IED per frame for ≥ 0.5 s | same | **[TBC]** |
| sharpness | VoL ≥ 0.8 × max over last 2 s and ≥ absolute floor | same | **[S:pech_pacheco_2000]; [TBC]** |
| exposure | clipped skin ≤ 1 %; skin median in middle of range | same | **[TBC]** |
| lighting balance | L/R cheek ratio in [0.67, 1.5] (frontal) | — | **[TBC]** |
| occlusion | brows, eyes, nose, mouth, jaw outline, ears (profile) unoccluded | same | **[TBC]** |

UX requirements:
* At 1.5–2 m the user cannot read the screen: **voice prompts + large arrows/colour border**, one instruction at a time, a confirmation tone when HOLD starts and a shutter sound on capture.
* Calibrate "neutral pitch" once per session: ask the user to look straight at a point at lens height with relaxed posture (natural head position **[S:lundstrom_1995]**); store the MediaPipe pitch as the session's zero (documented FH–NHP variation −7.1…+5.6° **[S:wozniak_2012]**).
* On macOS, if the only camera is a built-in webcam used at ≈ 50–70 cm, show the distance warning (bias ≈ 11–15 % **[DERIVED]**) and offer: (a) place the Mac/external camera farther away and use digital crop (needs enough resolution: IED ≥ 90 px), or (b) take the protocol photos with a phone and import originals. Whether Continuity Camera exposes intrinsics/which module it uses: **[TBV]** (calibration-data delivery is documented for iOS/Mac Catalyst, not native macOS **[S:apple_avcameracalibrationdata]**).

---

## Part (g) — Validation plan (for the validation team; synthetic renders of the 3D head scan first)

Render with a physically based pinhole camera (known intrinsics), then optionally add lens distortion, blur, noise, compression. Ground truth = the scan's 3D landmarks projected orthographically in a defined head frame (FH-aligned by annotating porion/orbitale on the scan).

| V# | Experiment | Factors / levels | Outputs / acceptance |
|---|---|---|---|
| V1 | Perspective sweep | D = 0.25, 0.3, 0.4, 0.5, 0.75, 1, 1.5, 2, 3, 5 m; f chosen to keep face size constant and also fixed-f | per-measure bias vs Table P1/§2.5; silhouette vs fixed-vertex discrepancy; C05 residual ≤ predicted eq. 4 (± 50 %) |
| V2 | Pose sweep | yaw, pitch, roll ∈ [−20°, 20°] step 2.5°, at 0.4 and 1.5 m; with/without real-intrinsics re-solve | MediaPipe pose error distribution; FH-to-MediaPipe pitch offset; per-measure sensitivities vs Part (d); C06/C07 residuals |
| V3 | Landmark noise | IED 40–600 px; image vs video (tracking) mode; 30 frames with sub-pixel jitter | per-landmark σ and bias; inter-frame correlation ρ; replace global MAE in c.2 |
| V4 | Iris scale | iris 10–150 px; gaze ±20°; lids partially closed; glasses | distance error vs eq. 9; MediaPipe-native vs full-res ellipse refinement |
| V5 | Off-axis & lens | field angle 0–40°; radial k1 ∈ {−0.1…+0.1}; stereographic face warp | detection of I03/I04; C08 accuracy |
| V6 | Lighting | key direction azimuth 0–90°, elevation −30…+60°; hardness (point vs area light); ratio 1:1–8:1 | SH direction error; landmark shifts; contour-score drift; threshold for I23 |
| V7 | Expression | blendshape-driven expressions at 0–1 | blendshape score vs ground truth; per-measure validity thresholds for I08–I13 |
| V8 | Degradations | Gaussian/motion blur; JPEG Q 10–95; HEIC; down/up-scaling ×0.25–4; skin smoothing; liquify warps | ROC of I18–I20, I25, I26; measurement drift; confirm "S" class |
| V9 | Multi-view fusion | head-turn video renders ± noise, unknown f | recovered f, face depth Δ, and measurement accuracy vs single image |
| V10 | Real-photo pilot (after V1–V9) | volunteers: protocol photos vs handheld selfies vs 3D scan/caliper | end-to-end grade calibration; retake-rule usefulness |

---

## Part (h) — Open questions / risks
* MediaPipe's pose accuracy and per-region landmark bias at large yaw/pitch are not published → V2/V3 are prerequisites for C03–C07.
* Photographic HVID vs biometric white-to-white definition offset (≈ 0.2 mm?) **[TBV]**.
* Residual phone distortion and undisclosed face warps (front cameras especially) **[TBV]** — may force "centre-only" geometry rules.
* No published population distribution of hand-held selfie distances → collect (anonymised, on-device) iris-based distance statistics if the privacy policy allows **[TBV]**.
* The canonical mesh is one average face; inter-individual variation of facial depth (σ_Δ) drives correction residuals → needs scan data (T15 datasets) **[TBV]**.
