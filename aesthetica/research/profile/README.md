# Lateral-view (profile) analysis — `aesthetica.profile`

Owner: Profile Analysis team. Code: `engine/aesthetica/profile/`, tests: `engine/tests/test_profile.py`,
tools: `research/profile/tools/`, results: `research/profile/results/`, sources: `research/profile/sources.json`,
registry proposals: `research/profile/proposed_registry_entries.yaml`, test fixture (CC-BY render):
`research/profile/fixtures/`.

**Why a separate module.** MediaPipe Face Landmarker does not handle true profiles: on development renders it found
the face up to 70° yaw (reporting only 41–47°) and nothing at 75–105°; on real profile photos (London set, 80 checked)
it returned a "face" for ~50 % with yaw either saturated at ~42–57° or a spurious near-0° fit. Profile analysis
therefore does not use face landmarks: it extracts the head/neck **silhouette**, locates soft-tissue landmarks on
its anterior outline and computes sagittal measurements.

![annotated profile](figures/annotated_render_base_yaw90.jpg)

*Fixture render (Lee Perry-Smith head scan, CC BY 3.0, Infinite-Realities; rendered with the validation harness):
extracted outline (orange), landmarks with 2-SD ellipses, E-line (green) and facial line n′–pg′ (pink).*

## 1. Integration (for the multi-view / pipeline team — `pipeline.py` is not edited by this team)

```python
from aesthetica.profile import analyze_profile          # -> ProfileResult (engine/aesthetica/profile/result.py)

faces = detect_faces(img)                               # may be [] or a spurious near-frontal fit on profiles
pose = estimate_camera_pose(img, faces[0]) if faces else None
# Call it for every input: it refuses frontal / three-quarter views itself (face skin on both outline sides, nasal
# protrusion < 9.5 mm). Do NOT pre-filter on MediaPipe yaw: ~half of real profile photos get a spurious MediaPipe
# fit, some with |yaw| < 20 deg.
prof = analyze_profile(img, faces[0] if faces else None, pose, options={"tta": 3})
# prof.status: "analyzed" | "partial" | "not_a_profile" | "failed"   (+ prof.reasons; refusals carry NO landmarks
#              or measurements)
if prof.status in ("analyzed", "partial"):
    measurements += prof.measurements        # MeasurementResult, per_input[0]["method"] == "profile_silhouette"
    issues += prof.quality_issues            # QualityIssue (types: occlusion.hair_forehead, occlusion.beard, ...)
    input_summary["profile"] = prof.to_dict()   # facing, pitch, silhouette, landmarks (+SD, fidelity), flags
```

* Never raises for image content; refusals carry reasons. A near-frontal MediaPipe pose is only *weak* evidence: it
  refuses the image only when the silhouette also lacks a profile-like nasal protrusion (§3.2).
* Options (`aesthetica.profile.DEFAULTS`): `tta` (3), `refine` (`edge+grabcut`), `mm_per_px` (+`scale_source`) to
  enable absolute-mm measurements, `assume_nhp` (photo taken in natural head position → image vertical is the true
  vertical; enables chin-projection measures), `pitch_override_deg` / `yaw_offset_override_deg` (known head pose,
  e.g. from multi-view fusion), thresholds listed in `analyze.py`.
* Registry ids are emitted where `registry/measurements.yaml` defines them (names/regions read from the registry);
  other ids are proposals (`per_input[0]["registry_id"] = false`). Fusion should not average the profile vertical
  proportions blindly with frontal ones (different menton definitions; see the proposals file).
* Runtime (this shared 4-core container, load average 35–60 from other jobs during the runs): median 3.0 s per
  1500×2000 render at `tta=3`, 2.3 s at `tta=1`; 2.7 s per 1350×1350 London photo at `tta=1`. Dominated by MediaPipe
  segmentation and GrabCut.

## 2. Method

```
image ─► global multiclass segmentation (square-padded) ─► head ROI (best face-skin component: area x compactness x
         (1-border contact)^2 - MediaPipe hallucinates "face skin" blobs on flat grey backgrounds)
      ─► crop pass (2.4 x face-skin height; multiclass + hair segmenter) ─► person component containing the face
      ─► facing direction ─► outer contour ─► anterior profile (vertex → face → neck; stops at clothing / crop)
      ─► stage-1 edge refinement along normals ─► stage-2 GrabCut in a ±band ─► short-radius edge refinement
      ─► head frame (pitch from the facial-line prior, iterated with landmark detection)
      ─► landmarks (+ flatness) ─► TTA passes (crop jitter) ─► Monte Carlo measurements ─► flags / gates
```

### 2.1 Silhouette
* **Segmentation**: MediaPipe selfie multiclass (background, hair, body skin, face skin, clothes, accessories)
  via `aesthetica.segment.models` (+ hair segmenter, first pass only). Person = 1 − P(background).
* **Edge refinement, stage 1**: for each outline sample the colour profile along the outward normal (±r px,
  r ≈ 1.6 model px) is projected onto the local foreground–background colour difference; the boundary is the
  parabolic peak of its derivative (prior towards the segmentation boundary), with a median filter against isolated
  jumps and a contrast gate (|F−B| ≥ 10). This removes the ~1–4 px outward bias of the up-sampled 256-px mask but the
  median filter also flattens narrow notches (stomion).
* **Stage 2 (default)**: GrabCut (Rother et al. 2004) on a crop ≤ 800 px, restricted to a ±max(4, 1.2r) px band
  around the stage-1 outline (inside = sure foreground, outside = sure background), followed by a ±2 px edge
  refinement without median suppression. Recovers the lip notch and resists background clutter.
* **Facing direction**: fraction of face-skin pixels just inside the left vs right head outline (hair/scalp is
  behind); a row-wise protrusion cue (nose) only breaks ties when the skin cue is weak (it was fooled by hair buns).
  Image is mirrored internally so the face points to +x; outputs are in original image pixels.

### 2.2 Head frame and pitch (Frankfort-plane proxy)
The profile is rotated into a head frame in which the Frankfort horizontal (FH) is horizontal. With no tragion /
orbitale model, pitch is estimated from the **soft-tissue facial line** n′–pg′ and the Holdaway soft-tissue
facial angle (FH to n′–pg′, norm 91°, i.e. pg′ ≈ 1° in front of the FH-perpendicular through n′) [holdaway_1983];
reported population SDs of that angle are 3.4–4.6° (secondary reports), so `head_pitch.sd ≈ 4.5°` is dominated by
between-person variation, not by image noise. Pitch and landmarks are iterated (frame-dependent extrema → facial
line → frame). If pogonion is not an extremum in the image frame (strongly tilted head / retruded chin) an initial
frame is taken from n′ → the outline point 80 mm (arc) below the nasal tip. Callers can pass a known pitch
(`pitch_override_deg`) or assert a natural-head-position photo (`assume_nhp`).
*Consequence*: chin projection against a vertical through n′ or sn would be circular with the facial-line prior and
is reported `not_measurable` unless an independent vertical is given.

### 2.3 Landmarks (operational definitions; `landmarks.py`)
| id | definition used | frame | primary source of the definition |
|---|---|---|---|
| g | most prominent point in front of the chord n′ → forehead point 45 mm (arc) above | invariant | Farkas 1994 (most prominent midline point between the brows) |
| n | deepest point behind the chord g → prn (nasofrontal concavity) | invariant | Holdaway 1983 / Legan & Burstone 1980 (soft-tissue nasion) |
| prn | outline maximum with the largest protrusion over ±25 mm arc, restricted to the face-skin part of the outline | weak | Farkas 1994 |
| c | tangent point of the line from sn to the lower nasal outline (columella tangent) | invariant | nasolabial-angle construction (Legan & Burstone 1980) |
| sn | deepest point behind the chord prn → ls | invariant | Farkas 1994 |
| ls, li | most anterior points of the upper / lower lip (alternating extrema below prn, detected at 1.2 mm scale) | FH | soft-tissue cephalometrics (Ricketts 1968 E-line uses the most prominent lip points) |
| sto | deepest point between the lips | FH | Farkas 1994 |
| sl | deepest point of the labiomental fold (soft-tissue B point) | FH | Legan & Burstone 1980 |
| pg | most anterior point of the chin; fallback when the chin is no separate extremum (flat labiomental region / retruded chin): tangent point of the line from n′ to the chin outline | FH (fallback invariant) | Farkas 1994 / Holdaway 1983; facial-plane tangent construction |
| gn | chin point farthest outside the chord pg → me | invariant | Farkas 1994 (constructed) |
| me | strongest convex turn (3 mm-scale curvature) of the chin into the submental outline | invariant | Legan & Burstone 1980 (lowest chin point; turning-point variant because the submental line often descends) |
| cer | innermost outline point between the submental and neck tangent points (iterated) | invariant | Legan & Burstone 1980 (cervical point) |
| nk | tangent point of the anterior neck line from cer (8–60 mm below) | invariant | Ellenbogen & Karlin 1980 (neck line) |
| ear | anterior border of the darkest skin blob in the ear-like region (tragion proxy) | — | heuristic, poor |

Plausibility gate: vertical spacings n–sn, sn–sto, sto–pg, sn–ls, sto–li, li–sl, sl–pg must fall in wide
anthropometric envelopes (fractions of n–pg) and in anatomical order; otherwise the lip/chin chain below the first
violation is dropped with a reason (catches extremum mis-assignment at oblique views / open mouths).

### 2.4 Uncertainty
Per landmark: (a) TTA scatter over `tta` silhouette passes with jittered crops (scale 0.92–1.08, shift ±3 %);
(b) **definition flatness**: half-width of the outline interval within 0.2 mm of the extremum criterion, as a
uniform SD along the outline (floor 0.25 mm). `ProfileLandmark.sd_px` combines both in image x/y.
Per measurement: Monte Carlo over passes × 6 along-outline jitter draws, plus pitch draws (frame-dependent measures)
and residual-yaw draws (AP foreshortening, SD 6° when unknown); value = median, SD = spread × a per-measure
calibration factor fitted on development renders (`engine/aesthetica/profile/sd_calibration.json`, §4.6).
Reliability uses the registry thresholds (deg: SD ≤ 1.5 high, ≤ 4 moderate; ratios: CV ≤ 2 % / 5 %) and absolute
thresholds for signed lip distances.

### 2.5 Measurements
Registry ids (definitions from `registry/measurements.yaml`): `facial_convexity_angle_deg` (g–sn–pg, >180 =
concave), `nasomental_angle_deg` (n–prn–pg; the "total facial convexity" variant through nasion),
`nasofrontal_angle_deg` (g–n–prn), `nasolabial_angle_deg` (c–sn–ls), `nasofacial_angle_deg`,
`mentolabial_angle_deg` (li–sl–pg), `cervicomental_angle` (me–cer–nk), `e_line_upper/lower_lip_mm` (only with a
known scale), vertical proportions `lower_face_proportion`, `thirds_mid_to_lower_ratio`,
`lower_third_lip_chin_ratio`, `nasal_height_proportion`, `chin_height_proportion` (head-frame vertical distances).
Always `not_measurable` from the silhouette: `nasal_tip_projection_ratio` (Goode needs the alar crease — not on the
outline) and `gonial_angle_softtissue_deg` (internal edge).
Proposed ids (`proposed_registry_entries.yaml`): `total_facial_convexity_angle_deg` (g–prn–pg),
`e_line_*_ratio` and `s_line_*_ratio` (% of line length; scale free), `s_line_*_mm`,
`chin_projection_zero_meridian_ratio`, `chin_projection_sn_vertical_ratio` (need an independent vertical),
`nasal_dorsum_convexity_ratio`, `nasal_tip_projection_sn_ratio` (silhouette proxy, *not* Goode),
`lower_face_throat_angle_deg`, `lower_vertical_height_depth_ratio` (Legan & Burstone), `forehead_inclination_deg`.
Norms are not attached here (population-specific; the registry keeps them); several community "ideals" for these
angles are conventions (evidence class 4).

### 2.6 Quality flags (`flags.py`; thresholds provisional, development data only)
| flag | rule | effect |
|---|---|---|
| hair_over_forehead | multiclass hair inside ≥ 30 % of the outline from g to 35 mm above, or hair at g/n | g-based angles & thirds withheld if at g/n; forehead inclination withheld |
| beard_over_chin_neck | hair-segmenter hair inside ≥ 35 % of sl–me or sl–neck outline | mentolabial, cervicomental, Legan neck measures withheld; E-line, convexity, lower proportions → low reliability |
| glasses | accessory class in the temple band at nasion level or on the g–prn outline | indicator (suspected) |
| open_mouth | lip-gap index (arc − chord between ls and li) / n–me > 0.06 | lip/chin measures → low reliability |
| head_pitch | |pitch| > 10° minor, > 20° major | neck angle low reliability above 20° |
| background_clutter | strong-gradient density in a band outside the facial outline > 0.05 or low-contrast fraction > 0.25 | indicator |
| ear_visible | ear-like structure found (else occluded by hair / not visible) | indicator |
| contour_end | clothing / crop / end of outline below the neck | neck measures low reliability with a collar < 30 mm below cer |
| profile gate (`gates.py`) | positive evidence of an UPRIGHT LATERAL HEAD required, see §2.7 | `not_a_profile`, reasons, no landmarks/measurements |

### 2.7 Positive-evidence gate (`gates.py`; added after the adversarial audit)
The pipeline sends every input without a usable frontal face here (upside-down photos, objects, backs of heads,
oblique views). Measurements are produced only if **all** checks pass; otherwise status `not_a_profile` with the
failed checks as reasons and no landmarks/measurements (`view.evidence.profile_gate` lists every check):
1. a head silhouette with a face-skin component exists (else "no head silhouette");
2. face skin on both sides of the head outline > 0.45 → frontal/oblique;
3. n′, prn, sn located; **one dominant convex nasal protrusion** of 9.5–32 mm (any other protrusion on the outline
   ≥ 20 mm away < 0.9 × the nose); with a near-frontal MediaPipe pose (|yaw| < 35°) ≥ 12 mm;
4. nose geometry along the outline: dorsum arc n′→prn 22–80 mm, tip→subnasale arc 5–35 mm, dorsum ≥ 1.2 × lower
   nasal outline (fails when the image is upside down);
5. the outline 5–30 mm above glabella is face skin or hair (≥ 55 %), i.e. forehead, not neck/shoulder;
6. clothing (if segmented) lies below the nasal tip and scalp hair (if segmented) not below the chin (head frame);
7. face skin is one-sided: facing side ≥ 0.30 and ≥ 0.25 more than the back side (frontal photos with hair over
   both cheeks reached 0.31–0.37 on both sides and passed checks 2–3 before this rule);
8. an ear-like structure, if found, lies ≥ 30 mm behind n′ and between glabella and menton level;
9. plausible size (n′–me′ ≥ 90 px, else `failed`) and |head pitch| ≤ 30°.
Results: §4.10.

## 3. Validation design (development data only)

**Ground truth** (`tools/profile_gt.py`): the validation-harness head scan (Lee Perry-Smith, CC BY 3.0) and the
development identities base, id01 (jaw width), id02 (midface/forehead), id03 (nose projection +18 %, chin +3 mm).
* Symmetry plane fitted to the harness GT landmark pairs; **midsagittal section** = exact plane/mesh intersection,
  traced as the outer boundary at 0.1 mm (mouth slit spanned like a silhouette).
* **Frankfort frame of the scan**: tragion and soft-tissue orbitale picked once on a near-orthographic 90° render
  (f35 400 mm, 3 m) and stored as triangle + barycentric coordinates (transported exactly to the deformed
  identities). FH is 2.85° (anterior end up) from the scan's native orientation; the picks carry ≈ ±2° definitional
  uncertainty (orbitale ±2.5 mm over a 73 mm baseline).
* **GT landmarks** = the engine's own operational definitions applied to the exact section in the exact FH frame
  (1 unit = 1 mm), so the evaluation measures silhouette extraction, pose/frame and localisation errors, not
  definitional disagreement between authors. GT image positions = exact projection of the 3D points; exact
  silhouette = union of projected mesh triangles rasterised at 8× supersampling.
* **GT measurements** = the same formulas on the GT section landmarks (orthographic, metric).

**Renders** (`tools/eval_renders.py`, 134 views, 1500×2000, f35 85 mm at 1.2 m unless varied; n′–me′ ≈ 430 px,
3.8 px/mm): yaw 60–110° (4 identities) and mirrored −75/−90/−105°; pitch ±5/10/15°; combined yaw+pitch; distance
0.3–3 m at constant face size (dolly); six lighting set-ups; dark/white/skin-coloured and three synthetic cluttered
backgrounds (composited through the exact alpha matte); down-scaling to n′–me′ ≈ 260/170/110/80 px.
**Real photos** (`tools/eval_london.py`): Face Research Lab London Set profiles (DeBruine & Jones 2017; first 50
subjects × left/right × neutral/smiling = 200 photos; kept local) — no landmark GT; used for detection, facing,
flags and left–right agreement. **GAN faces**: the 57 synthetic dev faces in `data/dev_faces/` are all frontal or
mildly oblique (all detected by MediaPipe, max |yaw| 44°), so none could be used for profile analysis.

## 4. Results (development renders unless stated; `results/*.json`, regenerate with the tools)

Ground-truth values of the base scan for orientation: facial convexity 173.5°, nasomental 135.1°, nasofrontal
137.1°, nasolabial 108.0°, mentolabial 139.7°, cervicomental 144.3°, E-line upper/lower lip −8.5 / −7.5 % of prn–pg
(−5.6 / −5.0 mm), lower-face proportion 0.556.

### 4.1 Silhouette accuracy (`results/silhouette_refinement.json`, 25 renders across yaw/pitch/lighting/background/resolution/distance)
Distance from the extracted outline (glabella → cervical point) to the exact mesh silhouette:

| refinement | median | p90 | median of per-image max | lip-region max | worst image p90 |
|---|---|---|---|---|---|
| segmentation only (256-px model, up-sampled) | 3.74 px (0.98 mm) | 5.70 px | 9.6 px | 9.6 px | 7.8 px |
| + stage-1 edge refinement | 0.12 px | 0.86 px | 9.6 px | 9.6 px (stomion notch lost) | 5.2 px |
| + stage-2 GrabCut band + short edge refinement (**default**) | **0.12 px (0.03 mm)** | **0.42 px (0.12 mm)** | 1.3 px | 1.1 px | 4.1 px (back-lit) |

Failure mode: light from behind (rim-lit, face in shadow) leaves a p90 of 4.1 px and a 10 px excursion at the lips.
A second failure (whole nasal tip dropped by the crop-pass segmentation on down-scaled images, 18 px p90) was fixed
by fusing the crop pass with the global pass (per pixel, the more confident "person" estimate).

### 4.2 Landmarks — nominal-like conditions (`results/eval_main_t1_summary.json`)
39 renders (one back-lit render refused by the gate): yaw 85–95°, |pitch| ≤ 10°, six lighting set-ups, 4 identities;
`tta=1`. Error = image distance to the
projected GT point, converted to mm at the midsagittal plane (3.8 px/mm).

| landmark | median (mm) | p90 (mm) | fidelity label |
|---|---|---|---|
| prn | 0.21 | 0.63 | good |
| ls | 0.16 | 0.37 | good |
| n | 0.31 | 1.01 | good |
| sto | 0.43 | 0.90 | good |
| pg | 0.54 | 0.84 | good |
| sn | 0.60 | 1.00 | good |
| li | 0.66 | 1.17 | good |
| sl | 0.99 | 2.54 | approximate |
| c | 1.03 | 1.55 | approximate |
| g | 1.15 | 1.66 | approximate |
| gn | 1.26 | 3.50 | approximate |
| cer | 2.75 | 3.74 | approximate |
| me | 4.07 | 4.66 | poor (systematic: curvature turning point of a rounded chin; GT flatness ±5 mm) |
| nk | 7.29 | 9.83 | poor (tangent point on a nearly straight neck; only its direction matters) |

Head pitch (facial-line prior) vs. the scan's true FH angle: MAE 0.35°, max 1.6° (nominal-like); 0.45° over the
±15° pitch sweep. **This is optimistic** — the scan's soft-tissue facial angle (91.2°) equals the prior (91°);
between-person variation (SD ≈ 4–5°) dominates in real use and is what `head_pitch.sd` reports.

### 4.3 Error versus residual yaw (all 4 identities, facing right; `tta=1`)
| yaw (deg) | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 100 | 105 | 110 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| median landmark error (mm) | 3.78 | 2.95 | 1.71 | 1.30 | 0.92 | 0.57 | 0.66 | 0.88 | 1.45 | 2.01 | 2.33 |
| MAE facial convexity (°) | 8.4 | 5.6 | 3.1 | 1.6 | 0.2 | 0.5 | 0.7 | 1.8 | 2.7 | 4.3 | 6.3 |
| MAE nasofrontal (°) | 3.0 | 3.1 | 8.9 | 9.2 | 4.7 | 1.7 | 2.7 | 6.0 | 8.6 | 4.7 | 2.7 |
| MAE nasolabial (°) | 4.0 | 2.6 | 2.0 | 1.3 | 0.8 | 0.6 | 0.4 | 1.4 | 1.4 | 3.0 | 2.2 |
| MAE mentolabial (°) | 16.3 | 7.9 | 5.9 | 2.8 | 2.0 | 3.3 | 0.7 | 1.1 | 1.9 | 8.4 | 15.8 |
| MAE cervicomental (°) | 36.0 | 29.0 | 21.9 | 11.5 | 3.2 | 1.7 | 2.7 | 3.1 | 2.2 | 1.8 | 3.0 |
| MAE E-line lower lip (% of prn–pg) | 2.3 | 1.9 | 1.4 | 1.3 | 0.2 | 0.3 | 0.3 | 0.8 | 1.2 | 1.5 | 1.7 |

Within 80–100° the profile measures are accurate; at ±15° nasofrontal and mentolabial degrade; at ≥ 20° (60–70°,
110°) errors are large and the views are **not** refused by the silhouette gates (§5). Mirrored views (−75/−90/−105°)
behave the same (median landmark error 0.89 / 0.53 / 1.99 mm); facing direction was correct on all 134 renders.

### 4.4 Other factors (median landmark error mm; MAE of convexity / nasofrontal / nasolabial / mentolabial / cervicomental in °)
| condition | lm (mm) | conv. | nasofr. | nasolab. | mentolab. | cervicom. |
|---|---|---|---|---|---|---|
| pitch ±5…±15° (24) | 0.66–0.90 | 0.5–0.8 | 1.8–2.6 | 0.6–0.9 | 0.6–1.0 | 2.6–3.0 |
| distance 0.3 m (dolly, f35 24 mm) | 1.48 | 2.3 | 7.8 | 1.2 | 2.4 | 1.3 |
| distance 0.45 m | 1.07 | 1.9 | 5.4 | 1.1 | 1.4 | 3.2 |
| distance 0.8–3 m | 0.48–0.55 | 0.1–1.3 | 0.8–3.2 | 0.2–0.7 | 0.6–1.6 | 2.9–3.1 |
| lighting: soft/hard/top/dim/warm | 0.53–0.76 | 0.6–0.8 | 2.2–3.2 | 0.4–0.8 | 0.4–0.7 | 2.6–2.9 |
| lighting: rim light from behind | 0.92 (1 of 2 refused by the gate: face skin not one-sided) | 0.4 | 3.4 | 0.9 | **16.4** | 5.3 |
| background dark / white / skin-coloured | 0.80 / 0.86 / 1.09 | 0.7–0.9 | 1.7–3.1 | 0.9–1.5 | 0.8–1.2 | 2.9–3.5 |
| background synthetic clutter (3 seeds) | 0.82–0.94 | 0.6–0.7 | 2.6–2.7 | 0.8–1.4 | 0.9–1.1 | 2.1–3.1 |
| resolution n′–me′ ≈ 250 / 166 / 104 px | 0.91 / 1.00 / 1.05 | 0.2 / 0.4 / 1.2 | 1.2 / 0.9 / 3.8 | 0.5 / 0.8 / 0.8 | 0.4 / 3.3 / 1.7 | 3.2 / 2.8 / 2.2 |
| resolution n′–me′ ≈ 75 px | 3/4 refused (size gate 90 px); the 4th had a wrong frame (pitch 34°) — now refused by the pitch-sanity gate (> 30°) |
| yaw+pitch combinations (80/10, 82/−8, 98/8, 100/−10) | 0.57–1.55 | 0.3–2.4 | 3.9–7.8 | 0.8–2.3 | 0.9–2.7 | 1.5–3.4 |

Close range (≤ 0.45 m) acts like an extra local yaw at the face front (perspective): the nasofrontal angle is the most
sensitive measure; profile photos should be taken from ≥ 0.8 m (telephoto / 2–3× lens on phones).

### 4.5 Measurements — nominal-like conditions (40 renders, `tta=1`)
| measurement | MAE | bias | p90 abs | | measurement | MAE | bias | p90 abs |
|---|---|---|---|---|---|---|---|---|
| nasomental (°) | 0.36 | +0.19 | 0.71 | | e_line_upper_lip_ratio (%) | 0.20 | +0.13 | 0.54 |
| nasofacial (°) | 0.37 | +0.32 | 0.70 | | e_line_lower_lip_ratio (%) | 0.29 | +0.21 | 0.62 |
| nasolabial (°) | 0.73 | −0.68 | 1.17 | | s_line_upper_lip_ratio (%) | 0.52 | +0.17 | 1.18 |
| facial convexity g–sn–pg (°) | 0.74 | +0.63 | 1.51 | | s_line_lower_lip_ratio (%) | 0.47 | +0.22 | 0.99 |
| total convexity g–prn–pg (°) | 1.50 | +1.50 | 1.90 | | lower_face_proportion | 0.02 | −0.02 | 0.03 |
| mentolabial (°) | 1.82 | −0.30 | 3.17 | | nasal_height_proportion | 0.02 | +0.02 | 0.02 |
| nasofrontal (°) | 2.79 | −2.79 | 4.21 | | thirds_mid_to_lower_ratio | 0.08 | +0.07 | 0.09 |
| cervicomental (°) | 2.83 | +2.78 | 3.25 | | chin_height_proportion | 0.07 | −0.07 | 0.09 |
| lower face–throat (°) | 0.90 | +0.21 | 1.73 | | lower_third_lip_chin_ratio | 0.07 | +0.07 | 0.08 |
| forehead inclination (°) | 0.96 | +0.72 | 1.33 | | nasal_tip_projection_sn_ratio | 0.01 | −0.01 | 0.02 |
| nasal_dorsum_convexity (%) | 0.22 | −0.09 | 0.47 | | lower_vertical_height_depth_ratio | 0.04 | −0.01 | 0.07 |

With the shipped SD calibration, 95 % CI coverage on these renders is 0.82–1.00 for 15 of the 22 measures,
0.59–0.77 for lower face–throat, height–depth ratio, nasolabial and S-line upper lip, and 0.18 for the nasal dorsum
convexity (its SD is far too small; treat as descriptive).
Biases come mostly from definitional sensitivity of the silhouette versus the midsagittal curve (next section) and
from the rounded-chin menton (chin_height_proportion −0.07 ≈ −20 % relative: treat proportions using `me` as
low-precision). With a known scale (`mm_per_px` = true value, fixture test) the E-line distances are reported in mm
(fixture: −5.6 mm GT, within ±1.5 mm).

### 4.6 Uncertainty calibration (`results/sd_calibration.json`, `tta=3`, 32 renders)
Raw Monte-Carlo spreads (TTA + definition flatness + pitch/yaw draws) under-cover for measures whose error is
dominated by systematic silhouette/definition effects. Per-measure factors = RMS(err/SD) on base + id01, clipped to
[1, 6], shipped in `engine/aesthetica/profile/sd_calibration.json`; checked on id02 + id03 (10 renders each, small):

| measure | factor | 95 % coverage on id02/id03 raw → calibrated |
|---|---|---|
| total_facial_convexity_angle_deg | 4.61 | 0.1 → 0.8 |
| facial_convexity_angle_deg | 4.19 | 0.5 → 1.0 |
| lower_vertical_height_depth_ratio | 3.41 | 0.3 → 0.8 |
| nasofrontal_angle_deg | 3.24 | 0.2 → 0.9 |
| nasal_dorsum_convexity_ratio | 2.70 | 0.6 → 0.8 |
| lower_face_throat_angle_deg | 2.54 | 0.5 → 0.7 |
| chin_height_proportion | 2.25 | 0.6 → 1.0 |
| cervicomental_angle | 1.86 | 0.9 → 1.0 |
| lower_third_lip_chin_ratio, s_line_lower_lip_ratio, nasomental, thirds, e_line_lower, lower_face_proportion, nasal_height_proportion, s_line_upper, nasolabial | 1.16–1.59 | 0.5–1.0 → 0.7–1.0 |
| e_line_upper_lip_ratio, mentolabial, nasofacial, forehead_inclination, nasal_tip_projection_sn | 1.00 | 1.0 → 1.0 |

The calibration is fitted on one scan's systematic errors; real-photo per-photo SDs from the London left/right
comparison (§4.9) are larger (they include asymmetry and posture). Landmark `sd_px` is the uncalibrated TTA +
flatness spread.

### 4.7 Definition sensitivity: midsagittal curve vs. orthographic silhouette envelope
A lateral photograph shows the *envelope* of the head, not the midsagittal curve. Applying the same definitions to
the exact orthographic envelope of each identity (`profile_gt.envelope_profile`) moves sn/c by 0.4–1.5 mm and cer/nk
by up to 3 mm, and changes nasofrontal by −0.8…−1.4°, nasolabial up to −1.1°, facial convexity −0.4…−1.1°,
mentolabial −0.4…+1.7°, cervicomental up to −1.2°, S-line lip ratios +0.5…+1.8 %. Roughly half of the nasofrontal
bias in §4.5 is this effect; the rest is perspective at 1.2 m.

### 4.8 What does (not) help: oracle experiments (`results/oracle_experiments.txt`)
* **True pitch instead of the facial-line prior** (32 renders, pitch ±15° and yaw+pitch): landmark error unchanged
  (0.51 mm), measurement MAEs within ±0.15° — the frame is not the limiting factor on this scan (it would be for
  real faces whose facial angle departs from 91°). The cervicomental angle got worse (2.7 → 6.3°) because the
  fixed-frame path refines the mm scale once less: the neck tangent window (8–60 mm) makes this angle sensitive to
  the scale estimate — a known fragility.
* **Residual-yaw de-foreshortening with the TRUE yaw** (`yaw_offset_override_deg`): mixed. At |Δyaw| ≥ 20° it
  fixes nasomental (3.2 → 1.0°) and helps mentolabial (10.8 → 8.3°) and E-line lower (1.8 → 1.3 %) but worsens
  nasofrontal (4.4 → 7.9°) and nasolabial (2.7 → 4.2°); at ≤ 10° it changes nothing material. The dominant error is
  that off-midline structures form the outline, which foreshortening correction cannot undo. Correction is therefore
  only applied when the caller supplies a measured yaw; by default an unknown residual yaw (SD 6°) only inflates the
  Monte-Carlo spread.
* **Ear-based yaw cue** (experimental, disabled): the ear heuristic found the auricle but its point jumped between
  the concha (7–8 mm from the GT tragion) and the cast shadow / helix (25–38 mm); the ratio (n′ − ear)/(n′–sn) fell
  monotonically with yaw on renders where it was stable (2.0 → 1.7 from 85 to 100°), but the London population
  reference is 2.36 ± 0.29 (n = 98, median ± 1.48·MAD) versus 1.9–2.0 for the scan at 90°, i.e. person-to-person
  spread ≈ ±12° of yaw. Not usable for gating; the ear is used only for the `ear_visible` flag.
* **MediaPipe as lateral-view evidence**: on 80 real London profiles it returned a face on 42 (yaw estimates either
  saturated at 42–57° or spurious near 0°); on 40 three-quarter views all 40, |yaw| 21–41°. Hence only weak evidence.
* **Lateral gate by nasal protrusion** (prn protrusion over ±25 mm arc): London 3/4 views 3.6–8.2 mm (24 images),
  profiles 12.3–22 mm (12), renders at 60–110° yaw 10.9–16.5 mm → threshold 9.5 mm refuses 3/4 views but not 60–70°.

### 4.9 Real photographs: London set profiles (no landmark ground truth)
50 subjects (26 male / 24 female as labelled in the dataset), left and right profile, neutral and smiling = 200
photos, `tta=1` (`results/london_summary.json`; per-image numbers stay in the git-ignored `validation/out`).
* Facing direction correct **200/200**. Status: 145 analyzed, 46 partial, **9 refused** by the profile gate
  (`not_a_profile`, §4.10): 7 because n′ or sn was not found (mostly smiling photos), 1 implausible pitch (38°),
  1 by the three-quarter rule (protrusion 11.1 mm, ear ratio 3.5) — i.e. 4.5 % false refusals of true profiles.
* Landmark found rate (all 200): g, n, prn, c, sn, ls, sto, li 95.5 %; sl 78.5 %; pg, gn, me 78 %; cer, nk 76 %.
  Missing chins are flat or retruded lower faces where neither the alternating-extremum rule nor the n′-tangent
  fallback finds a chin prominence (reported `not_measurable`, never guessed).
* Flags: open mouth 0–5 % neutral vs 32–44 % smiling (threshold 0.06 on the lip-gap index; neutral p95 0.041);
  fringe/hair over forehead 4–9 %; head pitch > 10° 0–15 %; background clutter 0–13 % (studio background; hair
  strands and stubble near the outline); glasses 0 %; **beard 0 %** — no full beards among these subjects, and the
  hair segmenter did not label the short beard of one subject as hair (P 0.1–0.3), so short beards/stubble are not
  flagged (they change the outline by at most a few mm; not quantified). Beard detection is therefore unvalidated.
* Head pitch (facial-line prior): median 1.1°, 5–95 % range −6.5…+9.4°.
* **Left–right agreement** (same person, same session, neutral; the per-photo SD below is SD(L−R)/√2 and also
  contains true facial asymmetry and posture changes between the two photos, i.e. it is an upper bound of
  measurement noise; R = 1 − per-photo var / between-subject var):

| measurement | pairs | median abs L−R | per-photo SD | between-subject SD | R |
|---|---|---|---|---|---|
| e_line_lower_lip_ratio | 39 | 0.54 % | 0.60 % | 5.24 % | 0.99 |
| e_line_upper_lip_ratio | 39 | 0.49 % | 0.50 % | 4.51 % | 0.99 |
| nasomental_angle_deg | 39 | 0.69° | 0.80° | 4.33° | 0.97 |
| facial_convexity_angle_deg | 37 | 0.89° | 1.05° | 5.52° | 0.96 |
| nasolabial_angle_deg | 48 | 1.38° | 1.98° | 10.45° | 0.96 |
| nasofacial_angle_deg | 37 | 0.39° | 0.56° | 2.80° | 0.96 |
| total_facial_convexity_angle_deg | 37 | 0.91° | 1.10° | 5.15° | 0.95 |
| s_line_lower_lip_ratio | 39 | 1.12 % | 1.44 % | 6.29 % | 0.95 |
| nasal_tip_projection_sn_ratio | 48 | 0.01 | 0.01 | 0.05 | 0.93 |
| lower_face_throat_angle_deg | 38 | 1.86° | 1.95° | 6.36° | 0.91 |
| nasal_dorsum_convexity_ratio | 48 | 0.50 % | 0.59 % | 1.81 % | 0.89 |
| mentolabial_angle_deg | 39 | 2.19° | 3.65° | 10.47° | 0.88 |
| s_line_upper_lip_ratio | 39 | 1.03 % | 2.20 % | 5.79 % | 0.86 |
| forehead_inclination_deg | 45 | 1.33° | 2.53° | 6.62° | 0.85 |
| cervicomental_angle | 38 | 4.88° | 5.51° | 13.61° | 0.84 |
| nasofrontal_angle_deg | 46 | 2.36° | 4.32° | 10.17° | 0.82 |
| lower_vertical_height_depth_ratio | 38 | 0.08 | 0.08 | 0.19 | 0.81 |
| lower_face_proportion | 39 | 0.02 | 0.02 | 0.03 | 0.67 |
| nasal_height_proportion | 39 | 0.02 | 0.02 | 0.03 | 0.66 |
| thirds_mid_to_lower_ratio | 37 | 0.07 | 0.10 | 0.17 | 0.64 |
| lower_third_lip_chin_ratio | 39 | 0.03 | 0.06 | 0.07 | 0.39 |
| chin_height_proportion | 39 | 0.04 | 0.04 | 0.05 | 0.37 |

  The vertical proportions that use the profile menton (chin height, lower-third split) are not reproducible between
  two photos of the same person (menton definition on rounded chins); the cervicomental angle varies by ~5° per photo
  (neck posture). The nasal and lip-line angles are reproducible. (An earlier version had a contour-label orientation
  bug on photos whose body touches the image border; fixing it reduced the per-photo SD of e.g. the cervicomental
  angle from 9.9° to 5.5° and of the E-line ratios from 1.6–2.4 % to 0.5–0.6 %.)
* Neutral → smiling (same side; median change): nasolabial −2.5°, mentolabial +5.8°, E-line upper lip −4.5 %,
  lower lip −2.8 %, facial convexity +2.6°, cervicomental −4.7°. A small nasolabial change is consistent with
  Parra et al. 2019 (104.6° vs 105.4°); lip and chin measures need a neutral, closed-mouth photo.

### 4.10 Profile gate: negatives and false refusals (`results/gate_eval.json`)
165 negative images, `tta=1`: upside-down / 90°-rotated frontal faces (self-test face, 11 dev GAN faces × 2, 20
London frontal photos upright and upside down), upside-down / flipped / rotated profiles (CC-BY fixture × 4, 20
London profiles × rot180 / rot90), 40 London three-quarter photos, renders at 45/50/55° (2 identities) and 135/160/180°
(back of head), 7 synthetic objects (shapes, a skin-coloured vase with a spout). **All 165 were refused with no
measurements** (before the gate: the upside-down profile fixture gave 5 measured values and 2 upright London frontal
photos 2–3). True profiles: 9/200 London photos (4.5 %) refused (above); renders: 1/130 true-profile renders refused
(back-lit, face skin not one-sided), 4 more `failed` for size (n′–me′ ≈ 75 px); renders at 60–75° are NOT refused.
True-profile accuracy is unchanged by the gate (§4.2–4.5 regenerated after it). The rules
were tuned on these same development images (no held-out negatives) — expect some leakage on unusual inputs.

## 5. Limitations (read before using the numbers)
* **Soft tissue only.** All landmarks are soft-tissue outline points; no skeletal inference (no bony nasion,
  A/B points, pogonion, gonion, mandibular plane). Cephalometric norms defined on bone are not applicable.
* **One scan.** Ground truth comes from one adult male head scan (bald, closed eyes and mouth, light stubble) and
  three smooth deformations of it. Accuracy numbers are development numbers on renders (rasterised, no depth of
  field, no lens distortion, perfect colour separation at the hairless scalp) — not population estimates and not a
  held-out validation. The held-out identities (id04–id08) were never rendered or opened by this team.
* **Pitch prior.** The scan's soft-tissue facial angle is 91.2° (≈ the Holdaway norm 91°), so the render pitch
  errors (< 1°) understate real-world error; expect SD ≈ 4–5° from between-person variation alone. Measurements that
  need a true vertical (chin projection vs. a nasion/subnasale vertical) are therefore withheld by default.
* **Oblique views are only partly rejected.** 45–55° views are refused by the profile gate (§4.10), but 60–75°
  views still look like profiles to the silhouette
  and produce biased values (see the yaw table: convexity +4–9°, mentolabial +4–17°, cervicomental −12 to −37° at
  60–75°). MediaPipe cannot help: it saturates at ~45° and fits spurious faces on real profiles. Capture guidance must
  enforce a true profile (rotate the body/chair; camera at the subject's eye height; ear canal and lower orbital rim
  level) and the ear-based yaw cue is experimental (disabled).
* **Silhouette ≠ midsagittal curve** away from 90° and at close range (perspective acts like a local yaw of
  atan(0.1 m / distance) at the face front): concave regions (nasion, labiomental fold, cervical angle) are filled by
  off-midline structures. The glabella/nasofrontal angle is the most affected (−5 to −10° at 95–100°).
* **Hair, beards, glasses, collars** change the outline; they are flagged and the affected measurements withheld or
  downgraded, never "corrected". Fringe detection relies on the multiclass hair class (eyebrows are labelled face
  skin by it, which avoids false fringe flags); beard detection relies on the hair segmenter (which also fires on
  bald scalps and eyebrows, so it is only evaluated on the chin/neck outline). Glasses detection is "suspected" only
  (no profile photos with glasses were available to tune it).
* **Ill-defined landmarks**: glabella on flat foreheads, menton on rounded chins (definition flatness up to ±5 mm
  along the outline on the scan), the neck tangent point, and the ear point (heuristic; 7–27 mm from the tragion on
  renders). Their along-outline uncertainty is reported and propagated.
* **Absolute millimetres** require a scale (`mm_per_px`); a single lateral photo has none. Scale-free `*_ratio`
  variants are provided.
* **Expression**: open mouth / smiling changes lip, labiomental and chin measures (flagged); nasolabial angle is
  expected to change little with a smile (Parra 2019: 104.6° vs 105.4°).
* **Thresholds** for flags and the profile gate were set on development renders and the London photos (both dev
  data, no held-out negatives) and are provisional; the gate refuses 4.5 % of true London profiles (mostly smiling
  photos without a detectable nasion/subnasale).


## 6. Literature sources for the measurement definitions (`sources.json`; records verified, full texts not read unless stated)
* Facial convexity g–sn–pg′, cervical point, lower face–throat angle, height–depth ratio: Legan & Burstone 1980,
  J Oral Surg 38:744–751 (PMID 6932485).
* Soft-tissue facial angle (FH to n′–pg′; pitch prior; 91° norm as reproduced by later studies): Holdaway 1983,
  Am J Orthod 84:1–28 (PMID 6575614).
* E-line (prn–pg′): Ricketts 1968, Am J Orthod 54:272–289 (PMID 5238879).
* S-line: Steiner 1953, Am J Orthod 39:729–755 (doi 10.1016/0002-9416(53)90082-7); Steiner 1959, Angle Orthod 29:8–29.
* Cervicomental angle: Ellenbogen & Karlin 1980, Plast Reconstr Surg 66:826–837 (PMID 7443846).
* Zero meridian (chin vs. nasion vertical): González-Ulloa & Stevens 1968, Plast Reconstr Surg 41:477–486
  (citation as in a publisher reference list; one index differs — check before quoting).
* True vertical line / natural head position clinical analysis: Arnett & Bergman 1993, AJODO 103:299–312;
  natural head position vs FH: Lundström et al. 1995, Eur J Orthod 17:111–120.
* Photogrammetric angular profile analysis in natural head position (incl. total facial convexity): Fernández-Riveiro
  et al. 2003, Eur J Orthod 25:393–399.
* Aesthetic triangle (nasofrontal, nasofacial, nasomental) and Goode tip-projection method: Powell & Humphreys 1984,
  *Proportions of the Aesthetic Face* (book; Goode 0.55–0.60 quoted from secondary sources).
* Landmark definitions: Farkas 1994, *Anthropometry of the Head and Face*.
* Population norms already in the registry: Wilson et al. 2023 (PRS Global Open 11:e4942); Othman et al. 2016.
* Smiling vs nasolabial angle: Parra et al. 2019. GrabCut: Rother, Kolmogorov & Blake 2004 (ACM TOG 23:309–314).
* Data: Face Research Lab London Set (DeBruine & Jones 2017, CC BY 4.0, doi 10.6084/m9.figshare.5047666; kept
  local); Lee Perry-Smith head scan (CC BY 3.0; Infinite-Realities) for renders and the fixture.

## 7. Files
* Engine: `engine/aesthetica/profile/{__init__,analyze,silhouette,landmarks,measures,flags,gates,ear,curve,result}.py`,
  `sd_calibration.json` (per-measure SD factors; `ear_yaw` reference kept for the disabled experimental cue).
* Tests: `engine/tests/test_profile.py` (18 tests: geometry helpers, synthetic-profile landmarking, rotation
  invariance, plausibility gate, formulas, registry-id consistency, flag logic, end-to-end on the CC-BY fixture,
  mirrored image + known scale, MediaPipe-disagreement handling; profile gate: upright/upside-down/rotated frontal
  face, upside-down/flipped/rotated profile, back of head (180°), 55° three-quarter render, non-face images).
* Requirements: `engine/REQUIREMENTS_profile.txt` (no new packages). **Packaging note for the coordinator**:
  `engine/pyproject.toml` declares no package data, so `aesthetica/profile/sd_calibration.json` (like
  `quality/thresholds.yaml`) is only present in editable installs; without it the module runs with SD factor 1
  (under-covering intervals). Add `[tool.setuptools.package-data] aesthetica = ["**/*.json", "**/*.yaml"]` or embed.
* Research: `tools/profile_gt.py` (GT), `tools/eval_renders.py` (render suite), `tools/eval_silhouette.py`,
  `tools/eval_london.py`, `tools/eval_gate.py` (negatives), `tools/report.py` (tables + SD calibration),
  `tools/figure_overlay.py`;
  `results/` (summaries), `figures/annotated_render_base_yaw90.jpg` (CC-BY render), `fixtures/` (CC-BY render + GT),
  `proposed_registry_entries.yaml`, `sources.json`.
* Git-ignored working data: `validation/out/profile_dev/` (renders, per-item JSONL, logs).

Reproduce: `python research/profile/tools/eval_renders.py render`, then `... run --tag main_t1 --tta 1`,
`... run --tag sdcal --tta 3 --groups lighting,yaw_pitch,distance`, `python research/profile/tools/report.py
calibrate --tag sdcal`, `python research/profile/tools/eval_london.py run --tta 1 --limit 50`,
`python research/profile/tools/eval_silhouette.py`; oracle runs: `eval_renders.py run --tag oracle_pitch --oracle
pitch --groups pitch,yaw_pitch` and `--tag oracle_yaw --oracle yaw --groups yaw,yaw_pitch`.

