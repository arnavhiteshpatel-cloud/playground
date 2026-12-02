---
title: How Aesthetica measurements work - values, uncertainty, status and reliability
category: methodology
evidence_classes: [1]
sources: [mediapipe_facemesh_v2_card, rufer_2005, hashemi_2015, wei_2021, ward_2018, vaca_2022, farkas_2005_international]
related_measurements: [facial_index, canthal_tilt_deg, interpupillary_distance_mm, nasal_width_mm, shape_typicality_distance]
last_reviewed: 2026-12-02
---

# How Aesthetica measurements work

Each measurement in Aesthetica is defined once, in a versioned registry: what it measures, which landmarks it uses, the formula, which view and photo conditions it needs, how sensitive it is to pose, light and distance, which published norms exist and what (if anything) research says about it. The engine computes the formula on your landmarks; the report explains the result. Every measurement has its own article in this encyclopedia.

## Kinds of values

- **Ratios and indices** (for example face height divided by face width) do not need to know the face's real size. They are the most robust kind of measurement.
- **Angles** (for example the tilt of the line between the eye corners) are in degrees.
- **Millimetre values** need an absolute scale. A photo has no ruler, so Aesthetica uses the coloured part of the eye (the iris), whose horizontal diameter is similar in most adults (about 11.7 mm, with a spread of roughly half a millimetre) [rufer_2005][hashemi_2015][wei_2021]. Millimetre values are therefore marked **estimated** and carry the extra uncertainty of that assumption.
- **Asymmetry indices** compare the left and right halves after removing head rotation.

## Uncertainty: the "±" and the interval

Landmarks are never placed perfectly; the model's average error is around 3 % of the eye spacing [mediapipe_facemesh_v2_card]. Aesthetica estimates the scatter for your particular photo by detecting landmarks repeatedly on slightly altered copies, computes the measurement on every copy, and adds known systematic effects (for example the drift caused by a few degrees of head turn [vaca_2022], or the uncertainty of the iris scale). The report shows:

- **value ± SD** - the best estimate and its standard deviation;
- **95 % interval** - the range that should contain the value for this photo 95 % of the time.

These intervals are lower bounds: they cannot include every systematic error of the landmark model.

## Status

| Status | Meaning |
|---|---|
| Measured | computed directly from landmarks in an adequate view |
| Corrected | computed after a pose or perspective correction that validation showed to reduce error |
| Estimated | the geometry or scale had to be inferred (for example millimetres from the iris, or a profile quantity from a frontal photo); less reliable |
| Not measurable | the photo cannot support this measurement (wrong view, occlusion, expression, quality); the reason is stated. A missing value is never filled in and never counted against you. |

## Reliability

Reliability combines the size of the uncertainty relative to how much faces differ, the fidelity of the landmarks used, the reliability of the facial region in this particular photo (hair over the brows, shadows, blur) and the quality issues that affect the measurement type. It is shown as **High**, **Moderate**, **Low** or **Unavailable**, always as a label and a colour.

## Roles

- **Descriptive** measurements are reported for information and are never scored.
- **Community** metrics are ones popular in looksmaxxing forums; they are computed with their definition stated, the claimed "ideal" is shown with its evidence class, and they are never scored.
- **Scored** measurements could feed a calibrated estimate only if supported by statistical evidence (class 2).

## Population norms are context, not targets

Where published norms exist - averages and spreads measured in named populations, such as North American, Malay or Kosovo adults [farkas_2005_international] - the report shows where your value sits relative to them. They describe how people in those groups measured; they are not ideals, they differ between populations and sexes, and photo-based proxies can differ systematically from caliper or 3D measurements.

## Evidence classes

Every interpretation carries a class: **E1** directly measurable characteristic · **E2** statistically supported association with attractiveness · **E3** subjective or variable preference · **E4** community-specific convention · **E5** speculative, unsupported or contradicted. Most measurements are E1 as measurements; their *association* with attractiveness is often still under review or unsupported.
