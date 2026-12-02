---
title: Facial anatomy and landmarks - what the app can and cannot locate
category: anatomy
evidence_classes: [1]
sources: [farkas_1994_book, kolar_salter_1997, othman_2016_malay, staka_2017_kosovo, wilson_2023_black_sa, farkas_2005_international, mediapipe_facemesh_v2_card, mediapipe_canonical_mesh, mediapipe_face_landmarker_docs, ricketts_1968, apple_selfie_mirror]
related_measurements: [facial_index, nasal_width_mm, canthal_tilt_deg, bigonial_bizygomatic_ratio, gonial_angle_softtissue_deg, nasolabial_angle_deg, forehead_height_mm]
last_reviewed: 2026-12-02
---

# Facial anatomy and landmarks: what the app can and cannot locate

Every Aesthetica measurement starts from **landmarks**: named points on the face such as the inner eye corner or the tip of the nose. This article explains where the landmark names come from, how they are found in a photo, and why some are much more trustworthy than others.

## Anthropometric landmarks

Facial anthropometry - measuring faces with calipers and, later, photographs and 3D scans - uses a standard set of soft-tissue landmarks with short abbreviations, largely codified by Farkas and colleagues [farkas_1994_book][kolar_salter_1997]. Examples:

| Abbreviation | Name | Where it is |
|---|---|---|
| n | nasion | the deepest point at the root of the nose, between the eyes |
| prn | pronasale | the most forward point of the nose tip |
| sn | subnasale | where the base of the nose meets the upper lip |
| en / ex | endocanthion / exocanthion | inner / outer eye corner |
| al | alare | the widest point of each nostril wing |
| ch | cheilion | mouth corner |
| ls / li | labrale superius / inferius | top of the upper lip / bottom of the lower lip |
| zy | zygion | the widest point of the face at the cheekbones |
| go | gonion | the jaw angle |
| me | menton | the lowest point of the chin |
| tr | trichion | the hairline in the midline |

Published norms (averages and spreads for named populations) are defined using these points, for example for North American, Malay, Kosovo Albanian and Black South African adults [farkas_2005_international][othman_2016_malay][staka_2017_kosovo][wilson_2023_black_sa].

## How landmarks are found in a photo

Aesthetica uses Google's MediaPipe Face Landmarker, which places 478 points on a face mesh [mediapipe_face_landmarker_docs][mediapipe_canonical_mesh]. These mesh points were not designed as anthropometric landmarks, so the project maintains a mapping from each anatomical landmark to one or more mesh points and rates how faithful each mapping is:

- **Good** - the mesh point sits on the same feature (eye corners, mouth corners, subnasale, nostril wings, pupils).
- **Approximate** - same region, but a systematic offset of a few millimetres is possible or the definition differs, for example zygion taken from the outline of the cheek rather than palpated bone, or the jaw angle taken from the visible outline.
- **Poor** - only a crude proxy.
- **Not available** - no mesh point corresponds. The hairline (trichion), the top of the head, the ear tragus and the eyelid crease are not part of the mesh; the hairline needs hair segmentation instead.

The model's own published accuracy is an average landmark error of roughly 2.6-3.2 % of the distance between the eyes [mediapipe_facemesh_v2_card] - around two millimetres for an adult face, regardless of camera resolution. Aesthetica estimates each photo's landmark scatter by re-running detection on slightly altered copies of the image and propagates it into every measurement's uncertainty.

## Soft tissue, not bone

Photographs show skin, not bone. Landmarks that anthropometrists find by touch - the zygomatic arch, the bony gonion, the orbital rim - can only be approximated. A "gonial angle" measured on a photo describes the visible jaw outline, which is shaped by muscle, fat and pose as well as by the mandible; the true bony angle needs an X-ray or 3D scan. Depth (how far forward a point is) is also only estimated from a single photo; MediaPipe's depth values are learned, not observed.

## What each view can measure

- **Frontal photos** measure widths and horizontal ratios best. Vertical proportions and the tilt of eye corners, brows and mouth corners are sensitive to head tilt (pitch). Symmetry needs a near-frontal view or pose correction.
- **Profile quantities** - nasal angles, chin projection, lip position relative to the nose-chin line [ricketts_1968], facial convexity - need a true side view. From a frontal photo they can only be estimated with large bias, so Aesthetica marks them as estimated or not measurable.
- **Not measurable from photos at all:** bony angles, true cheekbone projection, orbital vector and tear-trough depth.

## Left and right

Landmark sides follow anatomical convention: "right" is the subject's own right, which appears on the left of an unmirrored frontal photo. Front cameras may save mirrored images depending on a phone setting [apple_selfie_mirror]; a mirrored photo swaps left and right, which matters for left/right comparisons but not for widths or ratios.

## Why this matters for your report

A measurement is only as good as its landmarks. In the report, each measurement shows a status (measured, estimated or not measurable), its uncertainty and its reliability. Measurements built on approximate or poorly located landmarks are flagged, and those that need landmarks a photo cannot show are not reported at all rather than guessed.
