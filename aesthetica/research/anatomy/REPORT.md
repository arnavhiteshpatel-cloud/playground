# Facial anatomy & measurement methodology — Team 3 (2026-12-02)

Saved by the coordinator from Team 3's hand-back (subagent write guard). Registry: `registry/measurements.yaml` (94 measurements, all required fields + `reference_norms`, `community_claimed_ideal`, `tags`, `depends_on_regions`); landmark correspondences: `registry/landmark_map.yaml` (73 entries: 17 good, 45 approximate, 5 poor, 6 not available). Engine: `engine/aesthetica/measure/`. Sensitivity tables: `measurement_sensitivity.md`. Norm tables: `norms/`.

## Counts
- By region: eyes 14, nose 13, overall 8, brows 6, chin 6, jaw 6, lips 5, profile 5, cheekbones 4, mouth 4, philtrum 4, smile 3, forehead 2, lower_face 2, periorbital 2, midface 2, skin 2, one each for hairline, temples, hair, facial_hair, ears, neck.
- By role: 83 descriptive, 10 community, 1 scored (shape distinctiveness, evidence class 2; `not_measurable` until a population mean shape exists).
- 40 measurements carry population- and sex-specific norms from full-text tables; 31 carry community "ideals" kept separately (class 4/5); 57 evidence fields `to_be_reviewed` (for the science team).

## 1. Landmarks (Farkas soft-tissue → MediaPipe)
Definitions cross-checked against definition tables in Othman 2016, Staka 2017 and Wilson 2023 (Farkas 1994 book not accessed); verified visually on harness renders (yaw 0/±30/−40) and 34 synthetic StyleGAN2 faces (`figures/landmark_overlays_composite.jpg`).

| landmark | MediaPipe | fidelity |
|---|---|---|
| glabella | 9 | approximate |
| nasion | 168 | approximate |
| pronasale | 4 (true tip on all 34 test faces; not index 1) | approximate |
| columella c' | 19 | approximate |
| subnasale | 2 | good |
| labrale superius / inferius | 0 / 17 | good / approximate |
| stomion | midpoint 13, 14 | good |
| sublabiale | 18 | approximate (depth poor) |
| pogonion, gnathion, menton | 199, 175, 152 | approximate |
| endo-/exocanthion | 133/362, 33/263 | good |
| upper/lower lid points | 159/386, 145/374 | approximate |
| pupil | 468/473 | good |
| orbitale | 230/450 | poor |
| brow apex | 5 upper-brow vertices | approximate |
| frontotemporale | 54/284 | poor |
| zygion | widest bilateral pair of 127/234/93 | approximate |
| gonion | 172/397 | approximate |
| alare | widest bilateral pair of 129/102/49/48/64 | good |
| alar crease / subalare | 64/294, 98/327 | approximate |
| cheilion | 61/291 | good |
| Cupid's-bow peaks | 37/267 | approximate |
| trichion, vertex, tragion, eyelid crease | none | not available |

Index 10 is an upper-forehead mesh point, not the hairline. At eye level the face outline runs to the ear root. Choosing "most lateral" points independently per side mixed mesh levels under slight yaw → replaced by a widest-bilateral-pair rule. MediaPipe depth is implausible around chin and lower lip, so the soft-tissue gonial angle does not track real jaw differences.

## 2. What each view can measure
- Frontal: horizontal widths/ratios best; vertical proportions pitch-sensitive; canthal/brow/mouth-corner tilts pitch-sensitive; symmetry needs near-frontal or pose normalisation.
- Profile quantities (nasal angles, chin projection, E-line, convexity) are only estimable — with bias — from frontal photos; true lateral photos need a profile landmark model (MediaPipe fails beyond ~60–70° yaw).
- Need bone/3D/clinical exam: true gonial angle (cephalogram/CBCT), palpated zygion/gonion/frontotemporale, malar projection, orbital vector, tear-trough depth.
- No landmarks: pretarsal show, ears, neck. Skin and hair come from quality/segmentation.

## 3. Norms (mean ± SD, mm unless stated)
| measure | population | value | source |
|---|---|---|---|
| zy–zy | North American White men / women | 137.1 ± 4.3 / 129.9 ± 5.3 | Farkas 2005 via Staka 2017 tables |
| zy–zy | Japanese men / women | 147.2 / 141.2 | same |
| zy–zy | Kosovo Albanian men / women | 131.9 ± 6.7 / 123.9 ± 5.6 | Staka 2017 |
| al–al | North American White men / women | 34.7 / 31.4 | Farkas 2005 via Staka |
| al–al | African American men / women | 44.1 / 40.1 | same |
| al–al | Malay men / women | 39.6 / 36.7 | Othman 2016 |
| canthal tilt | Black South African women | 6.8 ± 2.7° | Wilson 2023 |
| nasolabial angle | Malay men / women | 105.1 / 101.9° | Othman 2016 |
| nasolabial angle | Black South African women | 85.6 ± 10.8° | Wilson 2023 |
| nasolabial angle | North American White / African American women | 104.2 / 73.9° | as reproduced in Wilson 2023 |
| E-line upper / lower lip | Caucasian adults | ≈ −4 / −2 | Ricketts 1968 (widely cited; SD not verified) |
| E-line upper / lower lip | Black South African women | +2.4 / +5.2 | Wilson 2023 |

Full Farkas 2005 table (as reproduced by Staka 2017) in `norms/farkas2005_via_staka2017.csv`, suspected typos flagged. Not used: Zhuang 2010 (full text blocked), Legan & Burstone 1980 numbers (abstract only), Chicago Face Database values (licence forbids publishing derived material). Norms are descriptive context per population — never universal ideals.

## 4. Computation
- Frames: raw landmarks levelled using 37 bilateral pairs; symmetry in a pose-normalised head frame (`compute_frame: head3d`); profile quantities in the sagittal plane.
- Status: validated NormalizedFace → `corrected`; unvalidated → fallback reported as `estimated`, low reliability.
- Uncertainty: formula evaluated over all landmark samples → SD, 95% CI; plus systematic terms (iris-scale prior ±4.2%; measured raw pose drift).
- Gating with explicit reasons: expression blendshape thresholds; quality issues by region/tag; region reliability; landmark visibility; resolution; per-measurement pose limits; poor landmark fidelity.
- 56 redundancy groups prevent double counting.

## 5. Community metrics
Included: canthal tilt, ESR, fWHR, midface ratio, EME angle, facial thirds, chin/philtrum, bigonial/bizygomatic, bitemporal width, frontal jaw angle, soft-tissue gonial angle, gonion height, nasofrontal/nasolabial/nasofacial/nasomental angles, tip projection, mouth/nose width, lip ratio, E-line, facial convexity, symmetry. Excluded: golden-ratio "phi mask" (class 5); "ear length = nose length" (no ear landmarks). Definition conflicts documented (e.g., community eye aspect ratio = width/height and lip ratio = lower/upper, inverses of ours).

## 6. Sensitivity (development data: harness renders + 34 synthetic faces)
- TTA spread ≤ 0.26 of between-face spread for every measurement (repeatability is not the bottleneck).
- Distance 3 m → 0.3 m: facial index +9.9, fWHR −0.27 (~2 between-face SDs each).
- Pitch: vertical proportions ~1.4 SD per 10°.
- Symmetry in raw 2D is meaningless off-frontal; head-frame computation cuts yaw drift 4–8×; residual drift added to uncertainty.
- Profile angles from frontal photos biased (nasofrontal −15.5°, nasolabial −15.3°) → estimated/low reliability.
- Glasses shift canthal tilt by 3.6°. Extreme lighting (90° side, under-lighting) shifts brow/eye-asymmetry measures up to ~3 between-face SDs. Stable down to ~45 px between outer canthi.
- Iris-based absolute scale may read ~5–10% low (implied IPD 58.5 mm vs ~63 mm expected) — to check on real photos.

## 7. Proposals to other teams
Core: document NormalizedFace frontal convention; validate perspective correction (largest single accuracy gain). Quality: publish `hairline.trichion_px` and skin/hair/facial-hair metric keys. Science: grade the 57 `to_be_reviewed` evidence fields. Validation: thresholds, eyelid/iris measures (needs open-eyed data), profile GT. Methodology: population reference mean shapes for shape distinctiveness. Scale: check iris-scale bias on real photos.

## 8. Reproduce
```
.venv/bin/python research/anatomy/tools/empirical_sensitivity.py
.venv/bin/python research/anatomy/tools/update_empirical.py
cd engine && ../.venv/bin/python -m pytest tests/test_measure_*.py
```
Credits: Lee Perry-Smith head scan (CC BY 3.0); synthetic faces from Hugging Face `javi22/this-person-does-not-exist-10k`.
