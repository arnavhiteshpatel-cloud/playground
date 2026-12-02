# formulas.md — Derivations for Aesthetica photographic robustness (T6 Photography & Optics)

Status: DRAFT v0.1 (2026-12-02). Every number in this file is either (a) **[S:id]** sourced (id refers to `sources.json`), or (b) **[DERIVED]** computed here from the stated model and assumptions, or (c) **[TBV]** to be validated by the validation team (synthetic renders of the 3D head scan, then real photos). Derived numbers are only as good as their assumptions; none of them is an empirical measurement.

Notation: camera centre C, image focal length in pixels `f_px`, 35 mm-equivalent focal length `f35` (mm), subject distance `D` measured from C to the most camera-facing facial point (nose tip, pronasale) unless stated, depth offsets `δ` measured *behind* the nose tip along the line of sight, head rotation angles yaw ψ (turn left/right), pitch θ (chin down = positive in this file), roll φ (in-plane tilt).

Reproducible code for all simulated tables: `derivations/sensitivity_sim.py` (output in `derivations/sensitivity_sim_output.txt`). It uses the MediaPipe canonical face mesh **[S:mediapipe_canonical_mesh]** — one generic average face — so it gives *orders of magnitude and directions*, not person-specific values.

---

## 1. Pinhole projection: distance changes shape, focal length only changes scale

A 3D point `(X, Y, Z)` in camera coordinates (Z = depth along the optical axis) projects to

```
x = f_px · X / Z + c_x ,   y = f_px · Y / Z + c_y            (1)
```

Local magnification of a small structure at depth Z is `m(Z) = f_px / Z` (pixels per mm).

**Consequences [DERIVED from (1)]**
1. Changing `f_px` (lens focal length, optical zoom, digital zoom, cropping + resampling) multiplies *every* image coordinate (about the principal point) by the same factor. All ratios and angles measured in the image are unchanged. Hence "focal length distortion" of faces does not exist in an ideal rectilinear camera; the *shape* change attributed to wide-angle lenses is caused by the short distance they are used at. This is stated explicitly by Burgos-Artizzu, Ronchi & Perona: crops of two images taken from the same distance with different lenses are identical apart from sampling resolution **[S:burgos_artizzu_2014]**; the same point is made for perceived selfie distortion by Cooper & Banks **[S:cooper_banks_2018]**.
2. Cropping a wide image = using a longer lens from the same position (same perspective), only with fewer pixels. "Stand back and crop" or "stand back and use 2x/3x" give the same geometry; the telephoto option just gives more pixels on the face.
3. Real lenses add radial distortion (section 5) and smartphone pipelines may add content-aware warps (section 5.3); those are *not* covered by (1) and must be treated separately.

## 2. Perspective ("selfie") magnification of near vs far facial points

### 2.1 Basic relation
Two facial structures at depths `D + δ1` and `D + δ2` (δ2 > δ1) with true sizes `s1`, `s2`:

```
(s1' / s2') / (s1 / s2) = (D + δ2) / (D + δ1) = 1 + (δ2 − δ1)/(D + δ1)          (2)
```

relative to an orthographic (infinitely distant) view. Relative to a reference distance `D_ref`:

```
B(D; D_ref) = [(D + δ2)/(D + δ1)] / [(D_ref + δ2)/(D_ref + δ1)]                  (3)
```

First-order: bias ≈ `Δ/D` with `Δ = δ2 − δ1`. To keep the bias below ε: `D > Δ/ε`.

### 2.2 Typical facial depth offsets
| quantity | value | source |
|---|---|---|
| nose protrusion (used by Ward et al.) | 21.1 mm (M) / 19.8 mm (F) | Ward 2018, table of population means **[S:ward_2018]** (data attributed to a US respirator-user head-and-face survey) |
| half head length (glabella to back of head ÷2, Ward's D3) | 98.7 mm (M) / 93.8 mm (F) | **[S:ward_2018]** |
| bizygomatic breadth | 143.5 mm (M) / 135.1 mm (F) | **[S:ward_2018]** |
| nose breadth | 36.6 mm (M) / 33.2 mm (F) | **[S:ward_2018]** |
| face depth (general) | "about 10 cm" | Burgos-Artizzu 2014 **[S:burgos_artizzu_2014]** |
| canonical mesh: nose tip → alar landmark (64/294) | 20.2 mm | **[S:mediapipe_canonical_mesh]**, computed |
| canonical mesh: nose tip → cheek-level face outline (234/454) | 99.1 mm | computed |
| canonical mesh: nose tip → near-tragion outline (127/356) | 94.8 mm | computed |
| canonical mesh: nose tip → chin (152) / forehead top (10) | 32.1 mm / 29.9 mm | computed |
| canonical mesh: inner vs outer canthus depth | 5.8 mm | computed |
| inter-individual SD of these depths | unknown | **[TBV]** (assumed 8 mm below for error budgets) |

### 2.3 Reproducing Ward et al. (2018) **[DERIVED]**
Ward et al. report a 30 % (men) / 29 % (women) increase of perceived nasal breadth relative to bizygomatic breadth at 12 in (30.48 cm) versus an orthographic projection, and "essentially no difference" at 5 ft **[S:ward_2018]**. Their exact distance reference is ambiguous in the letter. If the 12 in is taken to the nose tip, the alar plane sits one nose-protrusion behind it and the bizygomatic plane one more half-head-length behind, eq. (2) gives
`(304.8 + 21.1 + 98.7)/(304.8 + 21.1) = 1.303` (men) and `(304.8 + 19.8 + 93.8)/(304.8 + 19.8) = 1.289` (women), i.e. exactly their 30 % / 29 %. With the same model, 5 ft gives 1.064 (6.4 %) versus orthographic, so "12 in vs 5 ft" is ≈ 22 %, not 30 % (the 5 ft view is not orthographic). Popular summaries that say "30 % wider than at 5 ft" are therefore slightly off. Ward's depth (half head length, 98.7 mm) is larger than the canonical-mesh outline depth (≈ 79 mm alar → outline), so Ward's numbers are an upper-end estimate.

### 2.4 Table P1 — nose-to-face-width ratio bias versus orthographic **[DERIVED, eq. (2)]**
Camera distance D measured to the nose tip.

| D (m) | 0.25 | 0.30 | 0.35 | 0.40 | 0.50 | 0.75 | 1.00 | 1.50 | 2.00 | 3.00 | 5.00 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| canonical mesh (alar 20 mm → outline 99 mm) | +29.2 % | +24.6 % | +21.3 % | +18.8 % | +15.2 % | +10.2 % | +7.7 % | +5.2 % | +3.9 % | +2.6 % | +1.6 % |
| Ward/NIOSH male depths | +36.4 % | +30.7 % | +26.6 % | +23.4 % | +18.9 % | +12.8 % | +9.7 % | +6.5 % | +4.9 % | +3.3 % | +2.0 % |
| Ward/NIOSH female depths | +34.8 % | +29.3 % | +25.4 % | +22.3 % | +18.0 % | +12.2 % | +9.2 % | +6.2 % | +4.6 % | +3.1 % | +1.9 % |

Minimum distance for a bias below ε with Δ ≈ 79 mm: ε = 10 % → 0.79 m; 5 % → 1.58 m; 3 % → 2.6 m; 2 % → 3.95 m; 1 % → 7.9 m **[DERIVED]**.

Empirical anchors: Derakhshan et al. (12 subjects, DSLR + smartphone, 6 distances) found 12–19 % vertical midface stretching with 24/35/50 mm lenses at 8 in, and 18 % (8 in) / 12 % (12 in) with a smartphone, relative to a 60 in full-frame reference **[S:derakhshan_2023]**. Zhao et al. treat 1.4–2 m as acceptable "good portrait" target distances and use 1.6 m as canonical **[S:zhao_2019]**. ISO/IEC 39794-5:2019 (as summarised by Merkle et al.) requires a camera–subject distance of 0.7–4 m for reference face images **[S:merkle_2022]**. Burgos-Artizzu et al. state that beyond ≈ 5 m perspective approaches parallel projection **[S:burgos_artizzu_2014]**.

### 2.5 Whole-face simulation (canonical mesh, pinhole) **[DERIVED]**
Change vs orthographic (selected rows of `sensitivity_sim_output.txt`, section 1):

| measure | 0.30 m | 0.50 m | 1.0 m | 1.5 m | 2.0 m | 3.0 m |
|---|---|---|---|---|---|---|
| alar width / face width | +24.7 % | +15.2 % | +7.7 % | +5.2 % | +3.9 % | +2.6 % |
| fWHR (face width / glabella–upper-lip) | −20.2 % | −13.4 % | −7.3 % | −5.0 % | −3.8 % | −2.6 % |
| face width / face height | −17.0 % | −11.4 % | −6.2 % | −4.3 % | −3.2 % | −2.2 % |
| jaw width / face width | +4.7 % | +3.1 % | +1.7 % | +1.1 % | +0.9 % | +0.6 % |
| middle third / total height | +3.8 % | +2.3 % | +1.2 % | +0.8 % | +0.6 % | +0.4 % |
| nose length / face height | +4.9 % | +3.0 % | +1.5 % | +1.0 % | +0.8 % | +0.5 % |
| eye aspect (height/width) | +4.5 % | +2.8 % | +1.4 % | +1.0 % | +0.7 % | +0.5 % |
| brow height above lateral canthus / biocular width | +8.2 % | +5.1 % | +2.6 % | +1.8 % | +1.3 % | +0.9 % |
| intercanthal / biocular | +1.7 % | +1.1 % | +0.6 % | +0.4 % | +0.3 % | +0.2 % |
| canthal tilt | −1.0° | −0.6° | −0.3° | −0.2° | −0.2° | −0.1° |

Direction check: Bryan et al. measured a *smaller* facial width-to-height ratio in their 45 cm photos than in 135 cm photos **[S:bryan_2012]** — same direction as the simulation.

Caveat (important for face-outline measures): detectors place outline landmarks on the **occluding contour** (silhouette). At close range the silhouette moves forward onto the cheeks and ears disappear (Burgos-Artizzu; Zhao) **[S:burgos_artizzu_2014][S:zhao_2019]**, which narrows the apparent face even more than the fixed-vertex model predicts. For a sphere of radius R at distance L, the visible rim is a small circle at `R²/L` in front of the centre, with angular radius `asin(R/L)` instead of `atan(R/L)`. Treat outline-based widths at < 1 m as **[TBV]** with an extra negative bias.

### 2.6 Sensitivity of the correction to distance and face-depth errors **[DERIVED]**
If we correct ratios using an estimated distance `D̂` and an assumed depth offset `Δ̂`, the residual error of the first-order correction is

```
σ_resid ≈ sqrt( (Δ σ_D / D²)²  +  (σ_Δ / D)² )                         (4)
```

| D | bias Δ/D (Δ = 79 mm) | residual from σ_D = 10 % of D | residual from σ_Δ = 8 mm [TBV] | combined |
|---|---|---|---|---|
| 0.30 m | 26.3 % | 2.6 % | 2.7 % | 3.8 % |
| 0.50 m | 15.8 % | 1.6 % | 1.6 % | 2.3 % |
| 1.00 m | 7.9 % | 0.8 % | 0.8 % | 1.1 % |
| 1.50 m | 5.3 % | 0.5 % | 0.5 % | 0.8 % |

Interpretation: correction reduces but does not remove the selfie bias; at arm's length the residual (≈ ±4 %) is still as large as many "ideal ratio" tolerances. Prefer re-capture over correction when D < 0.5 m.

## 3. Field of view, focal length in pixels, and expected face size

35 mm-equivalent focal length is defined on the 43.27 mm diagonal of a 36 × 24 mm frame. For an image W × H pixels:

```
f_px = f35 · sqrt(W² + H²) / 43.27          ;    f35 = 43.27 / (2 tan(FOV_diag / 2))           (5)
```

Check against manufacturer data: Apple lists the iPhone 16 Pro 13 mm ultra-wide as 120° FOV and the 120 mm telephoto as 20° FOV **[S:apple_iphone16pro_specs]**; (5) gives 12.5 mm and 122.7 mm, so Apple's FOV figures are diagonal **[DERIVED]**. Google lists front cameras of 95° (Pixel 10), 96.1° (Pixel 10a), 103° (Pixel 10 Pro), 87° (Pixel 9 Pro Fold), rear wide 82° and 5x telephoto 22–23° **[S:google_pixel_specs]** → f35 ≈ 19.8, 19.4, 17.2, 22.8, 24.9 and 106–111 mm respectively, *if* those FOVs are diagonal **[DERIVED; convention TBV]**.

Expected face size (12 MP, 4032 × 3024; eye-centre distance 63 mm, face width 140 mm, HVID 11.7 mm) **[DERIVED]**:

| f35 | D | iris diameter | eye-centre distance (IED) | face width |
|---|---|---|---|---|
| 24 mm (main/wide) | 0.30 m | 109 px | 587 px | 1305 px |
| 24 mm | 1.50 m | 22 px | 117 px | 261 px |
| 48 mm (2x crop) | 1.50 m | 44 px | 235 px | 522 px |
| 77 mm (3x) | 1.50 m | 70 px | 377 px | 837 px |
| 100–120 mm (4–5x) | 1.50 m | 91–109 px | 489–587 px | 1087–1305 px |
| 100–120 mm | 2.00 m | 68–82 px | 367–440 px | 815–978 px |
| ~20 mm (front) | 0.45 m | 61 px | 326 px | 725 px |

Recommended capture with a 3x–5x camera at 1.5–2 m therefore keeps more than enough pixels; the binding constraint is the landmark model, not the sensor (section 7).

Selfie distance from face size (any image with known f35):  `D ≈ f_px · W_face / w_face_px` (with population face width; ±7–10 % from inter-individual width variation [TBV]); better: iris-based (section 6).

## 4. Pose: projected-length changes for points at different depths

### 4.1 General first-order rule ("depth slope") **[DERIVED]**
Orthographic projection, head rotated by a small angle α about an axis perpendicular to a segment of in-plane length L whose endpoints differ in depth by Δz:

```
L' = L cos α − Δz sin α     ⇒    δL/L ≈ −(Δz / L)·α − α²/2                         (6)
```

(sign of Δz relative to the rotation direction). For a *ratio* of two segments a, b rotated about the same axis: `δ(a/b)/(a/b) ≈ −(S_a − S_b)·α`, with depth-slope `S = Δz/L`. Segments that are frontoparallel (S ≈ 0) and symmetric pairs are first-order invariant; segments that run "into" the face (nose, chin–lip, brow–eye) are sensitive.

### 4.2 Yaw (about the vertical axis) **[DERIVED]**
For a symmetric bilateral pair at (±a, z_c) and a midline point at depth z_n (nose tip), with `h = z_n − z_c`:

```
horizontal width of the pair:          w' = 2a cos ψ   (all symmetric widths scale equally → ratios invariant in orthographic)
half-face widths (midline to sides):   a cos ψ ± h sin ψ
apparent asymmetry  (R − L)/mean  =    2 h tan ψ / a                                    (7)
```

With h = 99 mm, a = 77 mm (canonical mesh): **22.6 percentage points of apparent half-face asymmetry per 5° of yaw** (simulation: 22.6 pp orthographic, 24.7 pp at 1.5 m). To keep the yaw-induced asymmetry below 2 pp: |ψ| < atan(0.02 a / 2h) ≈ **0.45°**. No single-image pose estimator is that accurate (Face Mesh pose noise and clinical positioning SD are degrees, see 4.5), so midline-to-outline asymmetry measured on single photos is not interpretable unless yaw-compensated with a 3D model *and* depth-matched references are used. In absolute terms the yaw-induced midline offset is `h·tan ψ`: ≈ 1.73 mm per degree for outline points (h ≈ 99 mm; ≈ 1.2 % of face width per degree) but only ≈ 0.35 mm per degree for the inner canthi referenced to a nasion midline (canonical mesh h ≈ 20 mm; ≈ 0.25 % of face width per degree) **[DERIVED]**. Therefore: (i) express asymmetry in mm or as % of a *large* normaliser (face width), not relative to a small half-distance (which re-amplifies the error); (ii) prefer depth-matched bilateral pairs; (iii) always yaw-compensate and propagate the yaw uncertainty **[TBV]**.

Other yaw effects (simulation, orthographic, ±15°): face width/height −3.4 % (cos ψ), eye aspect of the eye turning away +10 % / toward −2 % (the far eye's width is foreshortened; [DERIVED], plus occlusion by the nasal bridge at larger yaw).

### 4.3 Pitch (about the left–right axis) **[DERIVED]**
Vertical distances between points at different depths change per (6). Chin-down (positive θ) shortens the lower face and lengthens the upper face in projection:

| measure (orthographic, change vs θ = 0) | θ = −15° (chin up) | −10° | −5° | +5° | +10° | +15° (chin down) |
|---|---|---|---|---|---|---|
| upper third / total | −4.4 % | −2.9 % | −1.4 % | +1.4 % | +2.9 % | +4.4 % |
| middle third / total | −4.4 % | −2.9 % | −1.5 % | +1.5 % | +2.9 % | +4.5 % |
| lower third / total | +6.2 % | +4.1 % | +2.0 % | −2.0 % | −4.1 % | −6.3 % |
| nose length / face height | −1.9 % | −1.3 % | −0.6 % | +0.6 % | +1.3 % | +1.9 % |
| chin height / lower third | +1.8 % | +1.2 % | +0.6 % | −0.6 % | −1.3 % | −2.0 % |
| fWHR | +6.7 % | +3.6 % | +1.4 % | −0.6 % | −0.4 % | +0.5 % |
| canthal tilt | −3.4° | −2.3° | −1.1° | +1.1° | +2.2° | +3.3° |
| brow height above lateral canthus / biocular | +10.3 % | +7.7 % | +4.2 % | −5.0 % | −10.7 % | −17.1 % |

**Cross-check against an empirical study [S:vaca_2022]:** with the Frankfort plane photographed at −15°…+15° (12 women, 80 mm effective focal length, eye-level camera), brow-peak height above the lateral canthus went from 24.2 mm (0°) to 20.5 mm (15° downward, −15 %) and 27.7 mm (15° upward, +14 %); intercanthal height (lateral canthus above medial) went from 2.55 mm to 4.39 mm (downward) and 0.13 mm (upward). For a ≈ 30 mm palpebral fissure **[assumption]** that is ≈ +3.5° / −4.6° of canthal tilt. The rigid-mesh prediction (−17 %/+10 % brow height; +3.3°/−3.4° tilt) agrees in direction and roughly in magnitude **[DERIVED]**. Not captured by the rigid model: eyelid–gaze coupling. When the head pitches but gaze stays on the lens, lids move with the eye (Vaca: vertical palpebral aperture 10.6 mm at 0°, 8.9 mm at +15° upward tilt; MRD2 and scleral show increase with downward tilt) **[S:vaca_2022]**. Eye-shape measures are therefore pitch-sensitive both geometrically and physiologically.

**Camera height = pitch.** Holding the camera a height `h_c` above eye level at distance D is, for the face's appearance, equivalent to a chin-down pitch of `atan(h_c / D)` (plus a small vertical off-axis term). Example: phone 20 cm above eye level at 50 cm → 21.8° equivalent chin-down → lower third / total ≈ −9 % (extrapolating the table; [DERIVED]). This is the "selfie from above" effect.

### 4.4 Roll
Roll is an in-plane rotation and is removed exactly in 2D by rotating the landmarks so the eye-centre line is horizontal (simulation: all ratios 0.00 % after de-roll). Without de-rolling, each canthal tilt changes by ±φ (one eye +φ, the other −φ) and midline asymmetry by ≈ 0.8 pp per degree **[DERIVED]**. Roll only matters for measures defined relative to *true vertical/gravity* (e.g., "head held level"), which a photo cannot provide without a level reference.

### 4.5 Viewing direction versus head rotation
What determines the 2D appearance is the head's orientation relative to the **line of sight** from the camera centre to the face, not to the optical axis. If MediaPipe gives head rotation `R` and translation `t` in camera coordinates, the viewing direction in head coordinates is `v = Rᵀ (−t/‖t‖)`; yaw_view = atan2(v_x, v_z), pitch_view = atan2(v_y, v_z) **[DERIVED]**. For a face at field angle 30° (edge of a 24 mm frame), using the optical-axis pose instead of `v` mis-states yaw by up to 30°. Note that MediaPipe's geometry pipeline assumes a virtual camera with 63° vertical FOV unless configured **[S:mediapipe_geometry_source]**, so `t` (and hence `v` for off-centre faces) is only correct after re-solving pose with the real intrinsics.

Reference precision: in a purpose-built clinical rig (rotating chair, mirror, 50 mm lens at 2 m), measured yaw/pitch/roll SDs were 1.4–2.4°, 2.4–3.2° and 2.0–3.4° across the 5 standard views **[S:zheng_2025]**. Home captures will be worse; pose must be measured, not assumed.

## 5. Lens distortion and off-axis perspective stretching

### 5.1 Radial (Brown–Conrady) distortion
Undistorted normalised radius r, distorted `r_d = r (1 + k1 r² + k2 r⁴ + k3 r⁶)` (+ tangential terms) **[S:zhang_2000]**. Local radial scale `dr_d/dr = 1 + 3k1 r² + 5k2 r⁴ …`, tangential scale `r_d/r = 1 + k1 r² + …`; small features near the edge are therefore anisotropically stretched by `≈ 2 k1 r²` **[DERIVED]**. Phones correct most lens distortion in the ISP (Apple lists "Lens correction" for both the ultra-wide and the front TrueDepth camera **[S:apple_iphone16pro_specs]**); residual distortion after correction is device-specific and unpublished **[TBV per device class]**.

### 5.2 Perspective (rectilinear) stretching off-axis
Even with zero lens distortion, an ideal rectilinear camera images a small sphere at field angle β with radial/tangential extent ratio `1/cos β` (radial magnification ∝ 1/cos² β, tangential ∝ 1/cos β) **[DERIVED]**. Simulation (canonical face looking at the lens, 0.4 m): face width/height +1.6 % at 10°, +6.8 % at 20°, +16.4 % at 30°, +32.8 % at 40° (horizontal offset → wider face). A 24 mm-equivalent camera has a horizontal half-FOV of ≈ 36°; a face near the left/right edge of the frame is therefore stretched by 15–30 %. This is the effect Shih et al. correct with face-local stereographic projection in wide-angle phone photos **[S:shih_2019]**.

### 5.3 Phone "face-aware" warps
If the phone applied a face-aware stereographic correction (Shih 2019 style) or any undisclosed warp, the image no longer obeys (1) near faces. Rule: for geometric measurement, require the face centre within ≈ 10° of the optical axis (bias ≤ 1.6 %, [DERIVED]); outside that, flag "off-centre face; geometry unreliable".

## 6. Iris-based absolute scale and distance

### 6.1 Distance from the iris
Treating the limbus as a circle of diameter H (horizontal visible iris diameter, HVID) at distance D:

```
D = f_px · H / d_px                                                                        (8)
```

where `d_px` is the imaged iris diameter. MediaPipe Iris uses exactly this similar-triangles idea with H ≈ 11.7 ± 0.5 mm and requires the focal length (from capture APIs or EXIF) **[S:mediapipe_iris_blog]**.

### 6.2 Population variability of H
| study | n | device | mean ± SD (mm) | notes |
|---|---|---|---|---|
| Rüfer et al. 2005 **[S:rufer_2005]** | 390 healthy white subjects (743 eyes) | Orbscan II | 11.71 ± 0.42 (M 11.77 ± 0.37; F 11.64 ± 0.47) | normal ranges M 11.04–12.50, F 10.70–12.58; decreases slightly with age |
| Hashemi et al. 2015 **[S:hashemi_2015]** | 4787 adults 40–64 y (Iran) | LENSTAR/BioGraph | 11.80 (95 % CI 11.78–11.81); ±2 SD range 10.8–12.8 (⇒ SD ≈ 0.5) | larger at younger age |
| Wei et al. 2021 **[S:wei_2021]** | 39,986 eyes, Chinese cataract patients (mean age 63.7) | IOLMaster 700 | 11.69 ± 0.46 | larger in males and younger patients |
| Venkataraman et al. 2010 **[S:venkataraman_2010]** | 73 eyes | Orbscan vs manual (Eyemetrics) | 11.74 ± 0.32 vs 11.92 ± 0.33 | method-dependent offset ≈ 0.2 mm |
| Alotaibi et al. 2025 **[S:alotaibi_2025]** | 82 Saudi adults | Pentacam AXL | 11.95 ± 0.39 | device/population offset |
| MediaPipe Iris **[S:mediapipe_iris_blog]** | — | — | 11.7 ± 0.5 | constant used for depth |
| Pirayesh et al. 2023 **[S:pirayesh_2023]** | 94 | photo-based | constant 12.2 used | MAPE 2.9 % (horizontal) / 4.3 % (vertical) for facial distances scaled by HVID |

Use **H = 11.7 mm, σ_H = 0.45 mm (CV ≈ 3.8 %)** as the default prior [DERIVED pooled choice], with an additional ±0.2 mm systematic uncertainty because biometer white-to-white and photographic HVID are not the same boundary definition (Venkataraman shows 0.2 mm method offsets) **[TBV]**.

### 6.3 Error propagation **[DERIVED]**

```
(σ_D / D)² = (σ_H / H)² + (σ_d / d_px)² + (σ_f / f_px)²                                    (9)
σ_d ≈ √2 · σ_edge   (two independent edge estimates; an ellipse fit to N edge points is better)
```

* Population term: 3.6–4.3 % (1 SD).
* Measurement term at full resolution (σ_edge = 1 px): 0.3 m with a 24 mm-equivalent front camera, d ≈ 109 px → 1.3 %; 1.5 m with 3x (77 mm), d ≈ 70 px → 2.0 %.
* Measurement term if the iris is measured inside the MediaPipe 256 × 256 face crop (face plus 25 % margin, so ≈ 1.1 crop-px per mm and d ≈ 13 crop-px): σ_edge = 0.5 crop-px → 5.4 %. **This is likely the dominant term for MediaPipe-native iris landmarks [TBV]**; refine the limbus on the full-resolution eye crop.
* Focal term: EXIF `FocalLengthIn35mmFilm` is an integer in mm (±0.5 mm ⇒ ±2 % at 24 mm, ±0.7 % at 77 mm) and rounding/cropping conventions vary **[TBV]**.
* Gaze/yaw: the horizontal iris diameter foreshortens by cos γ for an eye rotated γ from the camera direction (cos 15° = 0.966 → −3.4 %). Use the **major axis** of an ellipse fitted to the limbus, which is not foreshortened.
* Total (full-res, frontal, EXIF f): ≈ 4–5 % per eye (1 SD); averaging both eyes reduces only the measurement term (H is highly correlated between a person's eyes). This matches MediaPipe's reported mean relative depth error of 4.3 % (SD 2.4 %; 4.8 % with glasses) against an iPhone 11 depth sensor over 200+ participants **[S:mediapipe_iris_blog]**.

### 6.4 Using iris scale for absolute facial lengths
`L_mm = l_px · H / d_px` is valid only for structures at the iris depth. A structure δ behind the iris plane is mis-scaled by `δ / D` (e.g., cheek outline ≈ 70 mm behind the iris plane at 0.3 m → −23 %!) **[DERIVED]**. So absolute mm measurements must come from a perspective-aware 3D fit (iris scale + depth model), not from 2D pixel ratios. Error budget for an absolute length at the iris depth: `sqrt(CV_H² + (σ_d/d)² + (σ_l/l)²)` ≈ 4–6 % (1 SD) — wider than most absolute-size claims an aesthetics app would want to make. Report absolute sizes only with intervals.

## 7. Landmark noise floor from the Face Mesh model card

Face Mesh V2: input is the face crop with a 25 % margin on each side resized to 256 × 256; IOD-normalised mean absolute error (Euclidean, 2D) 2.62 % in tracking mode, 3.24 % in re-acquisition (single image) mode, human inter-annotator 2.56 %; per region 2.06–3.27 % (tracking) and 2.67–3.85 % (re-acquisition); IOD = distance between eye centres (midpoints of the eye corners) **[S:mediapipe_facemesh_v2_card]**. Out of scope: > 80° rotation, > 8° inclination of the crop, < 50 % visible, faces too small to rescale to 192 × 192 without degradation **[S:mediapipe_facemesh_v2_card]**.

**[DERIVED]** with eye-centre distance ≈ 63 mm (canonical mesh: (biocular 89 mm + intercanthal 37 mm)/2):
* mean landmark error ≈ 0.0262 × 63 ≈ 1.65 mm (tracking), 2.0 mm (single image) — **independent of camera resolution** once the face crop is ≥ 256 px, because the network sees 256 px.
* For an isotropic 2D Gaussian, mean Euclidean error = σ·√(π/2) ⇒ per-axis σ ≈ 0.80 × MAE ≈ 1.3 mm (tracking) / 1.6 mm (single).
* A distance between two landmarks with independent errors: σ ≈ √2 × 1.3 ≈ 1.9 mm (tracking) / 2.3 mm (single). Correlated errors between neighbouring landmarks would reduce this **[TBV]**.

| feature length (typical) | σ / length, single image | σ / length, 30-frame average (if errors independent across frames; they are not fully) |
|---|---|---|
| vertical palpebral aperture ≈ 10 mm | ≈ 23 % | ≈ 4 % [TBV] |
| alar width ≈ 33 mm | ≈ 7 % | ≈ 1.3 % [TBV] |
| intercanthal ≈ 33–37 mm | ≈ 6–7 % | ≈ 1.2 % [TBV] |
| mouth width ≈ 50 mm | ≈ 4.6 % | — |
| face height ≈ 120 mm (nasion–menton) | ≈ 1.9 % | — |
| face width ≈ 140 mm | ≈ 1.6 % | — |
| canthal tilt (eye width ≈ 26 mm, canonical mesh) | ≈ ±5° (angle σ ≈ 2.3 mm / 26 mm rad) | ≈ ±1° [TBV] |

Minimum resolution (so the 256-px crop is not upsampled): crop width = 1.5 × face-box width ≥ 256 px ⇒ face-box width ≥ ≈ 171 px ⇒ eye-centre distance ≥ ≈ 70 px; the model card's "rescalable to 192 × 192" limit corresponds to face-box ≥ 128 px (IED ≈ 53 px) **[DERIVED]**. For comparison, ISO/IEC 39794-5:2019 requires IED ≥ 90 px for face images (best practice 240 px for most capture paths) **[S:merkle_2022]**, and the OFIQ reference implementation of ISO/IEC 29794-5 maps IED to quality with a sigmoid centred at 70 px **[S:ofiq]**. Engineering default: **IED ≥ 90 px hard minimum, ≥ 180 px preferred** (headroom for sub-pixel refinement on full-res crops).

## 8. Absolute distance and focal length from face shape alone (identifiability)

Under weak perspective only the scale `s = f_px / D` is observable; f and D trade off exactly. Perspective cues (eq. 2) carry information about `D` itself through `Δ/D`, but only if the face depth Δ is known. With an unknown person Δ varies, and different faces at different distances produce the same 2D landmarks (Bas & Smith: perspective ambiguity in 3DMM fitting) **[S:bas_smith_2019]**. First-order identifiability **[DERIVED]**:

```
σ_D / D  ≳  sqrt( (σ_Δ / Δ)²  +  (σ_ratio / (Δ/D))² )                                   (10)
```

where σ_ratio is the landmark-noise standard deviation of the perspective-sensitive ratio (≈ 5–7 % single-image for nose/face width, section 7). At D = 0.3 m (signal Δ/D ≈ 26 %) the second term is ≈ 25 % → coarse but usable; at D = 1.5 m (signal ≈ 5 %) it exceeds 100 % → distance not identifiable from shape. Empirically, shape-only distance regression on CMDP reached r ≈ 0.75 / R² ≈ 0.5 with manual landmarks and was worse at large distances **[S:burgos_artizzu_2014]**; a learned classifier reached 8.2 % mean distance error on synthetic 23–160 cm data **[S:zhao_2019]**; FacialSCDnet reports < 6 cm average error up to 6 m on its own dataset **[S:bermejo_2022]** (generalisation to phones TBV). Recommended: use EXIF focal + iris scale for D (eq. 8), and use shape-based perspective only as a consistency check or when EXIF is missing and D is short.

Unknown-focal PnP (P4Pf; UPnP) can estimate f with a known 3D model **[S:bujnak_2008][S:penate_sanchez_2013]**, but with a *statistical* face model the shape-vs-distance ambiguity above remains; multi-view video (head rotation, section 10) breaks it because the same rigid face is seen from several directions **[S:schonberger_2016]**.

## 9. Lighting model (for estimation of light direction)

Lambertian irradiance from distant lighting is well approximated by the first 9 spherical-harmonic (SH) terms **[S:ramamoorthi_2001][S:basri_jacobs_2003]**:

```
I(p) ≈ ρ(p) · Σ_{l≤2} Σ_m  Â_l L_lm Y_lm(n(p)),   Â_0 = π, Â_1 = 2π/3, Â_2 = π/4                 (11)
```

with surface normals `n(p)` from the fitted face mesh and pixel intensities linearised (undo sRGB/HLG transfer). The first-order coefficients give a dominant light direction `ℓ ∝ (L_11, L_1−1, L_10)` (x, y, z ordering per the real-SH convention used) and a directionality index `‖L_1‖ / L_00` **[DERIVED usage]**; Johnson & Farid estimate such low-order lighting from a single image for forensic consistency checks **[S:johnson_farid_2007]**. Violations: cast shadows, specular highlights (mask the brightest skin pixels), non-uniform albedo (beard, makeup), and phone HDR/local tone mapping (which compresses shading non-linearly **[S:hasinoff_2016]**). Thresholds for "harsh"/"directional" light: **[TBV]**.

## 10. Video: motion blur and redundancy

Blur length of a landmark moving at image speed `v` (px/s) during exposure `t_e`: `b = v · t_e`. For a head turning at angular speed ω about a vertical axis ≈ 0.1 m behind the face surface: `v ≈ f_px · ω · 0.1 m / D` **[DERIVED]**. Example: ω = 30°/s, f_px = 2800, D = 0.45 m, t_e = 1/60 s → v ≈ 326 px/s → b ≈ 5.4 px (sharpness-critical). Auto-capture should require landmark speed × exposure < 1 px at the analysis scale **[TBV threshold]**.

Independent-information heuristic: frames closer than the landmark noise in pose (e.g., < 1–2° apart) add little geometric information; select frames on a pose grid (e.g., 5° yaw bins) and keep the sharpest per bin **[DERIVED heuristic; TBV]**.

## 11. Blur and compression metrics (definitions)

* Variance of Laplacian (VoL): `VoL = Var(∇²I)` over the face skin/feature region **[S:pech_pacheco_2000]**; one of many focus operators compared by Pertuz et al. **[S:pertuz_2013]**. VoL depends on content and scale → compute on a face crop resampled to a fixed IED (e.g., 128 px) and compare against the person's own other frames or a calibrated distribution **[TBV thresholds]**.
* Edge-width / perceptual blur: Marziliano et al. (edge width), Crété et al. (re-blur comparison), CPBD (cumulative probability of blur detection) **[S:marziliano_2004][S:crete_2007][S:narvekar_2011]**.
* JPEG blockiness: ratio of luminance discontinuities at 8 × 8 block boundaries to within-block differences **[S:wang_bovik_evans_2000][S:wang_sheikh_bovik_2002]**; JPEG quality from the quantisation table (libjpeg scaling) [standard practice; TBV]; double compression via JPEG ghosts **[S:farid_2009]**.
* Resampling (upscaling) detection: periodic correlations of interpolated pixels show as peaks in the spectrum of a linear-predictor residue **[S:popescu_farid_2005]**.
