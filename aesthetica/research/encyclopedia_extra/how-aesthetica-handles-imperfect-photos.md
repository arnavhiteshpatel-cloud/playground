---
title: How Aesthetica handles imperfect photos
category: methodology
evidence_classes: [1]
sources: [mediapipe_facemesh_v2_card, mediapipe_blendshape_v2_card, ward_2018, burgos_artizzu_2014, pech_pacheco_2000, wang_bovik_evans_2000, ofiq, merkle_2022, rathgeb_2020_prnu, jenkins_2011, zheng_2025]
related_measurements: [skin_texture_index, forehead_height_mm, upper_third_proportion, canthal_tilt_deg, facial_asymmetry_index, nasal_width_mm]
last_reviewed: 2026-12-02
---

# How Aesthetica handles imperfect photos

Almost no real photo is taken under laboratory conditions. Rather than refusing imperfect photos or silently measuring them as if they were perfect, Aesthetica follows four rules: **detect** what is wrong, **correct** only where a correction has been validated, **widen uncertainty** for what remains, and **withhold** what cannot be measured. It then tells you how to take a better photo.

## 1. Detect

Each photo is checked for:

- **Geometry:** head turn, tilt and roll; camera distance and focal length; how far the face is from the centre of a wide-angle frame.
- **Expression:** smiling, open mouth, squinting, raised or lowered brows, gaze direction, read from the landmark model's expression scores [mediapipe_blendshape_v2_card].
- **Occlusion:** hair, glasses, hands, beards, cropping at the frame edge, and parts of the face hidden by the head's own rotation.
- **Light and exposure:** overhead, side or under-lighting, back-lighting, colour casts, clipped highlights or shadows.
- **Image integrity:** blur [pech_pacheco_2000], noise, heavy JPEG compression [wang_bovik_evans_2000], upscaling, screenshots, low resolution [merkle_2022][ofiq], and signs of retouching or beauty filters [rathgeb_2020_prnu].

Every detected issue is reported with how it was detected:

| Detection | Meaning |
|---|---|
| Measured | a quantity computed directly (for example a head angle or camera distance) |
| Reliable detection | a validated or clear-cut detection (for example hair covering most of the forehead) |
| Suspected | an indicator only (for example possible skin smoothing); never blocks an analysis on its own and never changes numbers silently |

## 2. Correct - only when validated

Some effects can in principle be undone: head roll exactly, head turn and camera perspective approximately by re-projecting the landmarks with a 3D face model. A correction is switched on only after the validation team has shown on test data that it reduces error. Until then, values computed without correction are labelled **estimated** and carry the uncertainty of the uncorrected effect. Each issue in the report states whether a correction was performed, by which method, and whether that method is validated.

## 3. Widen uncertainty

Remaining effects are converted into uncertainty. For example, a measurement known to drift with head tilt receives an extra uncertainty term computed from the actual tilt in your photo; a millimetre value receives the uncertainty of the iris-based scale; a region partly covered by hair has lower reliability. This is why the same measurement can be "High" reliability in one photo and "Low" in another.

## 4. Withhold

When a measurement's requirements are not met - wrong view, the relevant region hidden, the expression changes it - it is reported as **not measurable** with the reason. It is never filled in with an average and never counted against you. When the photo evidence is too weak overall, the overall estimate is withheld too, and the report says so explicitly instead of showing a number.

## 5. Guide the retake

Each issue comes with what to do about it - for example "pull hair back from the forehead and brows" or "use the rear camera from about 1.5-2 m". Close-range selfies are the most common problem: at 30 cm the nose appears around 30 % wider relative to face width than from far away [ward_2018], while zooming from further away removes the effect [burgos_artizzu_2014].

## 6. Use more than one photo

The same person looks different from photo to photo [jenkins_2011]. Clinical protocols use several standard views [zheng_2025]. Aesthetica is designed to combine several photos or video frames, weighting each measurement by the quality of each input; in engine builds without the fusion stage it uses the most frontal, highest-resolution photo and says so. The report always lists which photos were used for what.

## What you see in the report

- An **Input quality** section per photo: pose, distance, focal length, perspective strength, expression, and a table of issues with evidence, affected regions and measurements, correction performed, remaining uncertainty, impact and instruction.
- **Region reliability** chips (for example "Forehead: Unusable - hair covering the face").
- Per-measurement **status** and **reliability**, so you can see exactly which numbers to trust.
