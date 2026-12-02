---
title: Limitations of photographic face analysis
category: methodology
evidence_classes: [1, 2, 3]
sources: [mediapipe_facemesh_v2_card, bas_smith_2019, burgos_artizzu_2014, jenkins2011, todorov_porter2014, holzleitner2019, hehman2017, kramer2018, liang2018, kleisner2023, coetzee2014, farkas_2005_international, rufer_2005, hashemi_2015]
related_measurements: [gonial_angle_softtissue_deg, nasolabial_angle_deg, e_line_lower_lip_mm, interpupillary_distance_mm, shape_typicality_distance, skin_texture_index]
last_reviewed: 2026-12-02
---

# Limitations of photographic face analysis

Aesthetica tries to be honest about what a photo can and cannot tell. These limits apply to every app that analyses faces from photos, including this one.

## 1. A photo is a projection

A face is three-dimensional; a photo records it from one point. Distance, lens position, head angle and expression change measured proportions [burgos_artizzu_2014], and from one photo some differences in face shape cannot be separated from differences in camera distance [bas_smith_2019]. Corrections reduce but do not remove these effects.

## 2. Landmarks are estimates

The landmark model's average error is around 3 % of the distance between the eyes [mediapipe_facemesh_v2_card] - about 2 mm, independent of the camera's resolution. Fine differences of a millimetre or a degree are usually within noise. Depth (how far forward a point lies) is learned by the model, not observed.

## 3. Skin, not bone

Photos show soft tissue. Bony landmarks and angles (the true jaw angle, cheekbone projection, orbital rims) can only be approximated from the outline, which also depends on fat, muscle and pose. Profile quantities need a true side view.

## 4. No ruler in the picture

Absolute sizes in millimetres rely on the assumption that the iris has a typical diameter; real irises vary by roughly ±0.5 mm between adults [rufer_2005][hashemi_2015], so millimetre values carry about 4-5 % extra uncertainty even before other errors. Ratios avoid this problem.

## 5. One photo is one sample

People look different from photo to photo; for ratings, variation within a person across photos can rival or exceed variation between people [jenkins2011][todorov_porter2014]. Several photos taken under standard conditions give a much better picture than one.

## 6. Uncertainty intervals are lower bounds

Reported intervals capture landmark scatter and known, modelled effects. They cannot capture every systematic error of the landmark model or a person's unusual anatomy.

## 7. Norms are population-specific

Published norms describe particular groups measured in particular ways [farkas_2005_international]. They differ between populations, sexes and ages, and photo proxies may not match caliper or 3D methods. A value outside a group's range is not a flaw.

## 8. Attractiveness is partly personal

Even a perfect prediction of a panel's average rating would agree only moderately with any one person, because individual taste is as large as shared taste [hehman2017][kramer2018][holzleitner2019]. Raters also use scales differently [kleisner2023], and agreement is lower for faces from unfamiliar groups [coetzee2014]. Image-based models learn their training raters' consensus, including hair, make-up and photo style [liang2018].

## 9. Not covered

Aesthetica does not analyse personality, health, intelligence or worth - faces do not reliably reveal these. It does not infer sex, ethnicity or age (sex presentation is chosen by the user), and it does not provide medical advice. Educational articles on medical procedures are not recommendations.

## 10. Software and data limits

The current engine build may lack some stages (for example the methodology, fusion, guidance or recommendation modules); reports state exactly which parts are unavailable. Validation of corrections and thresholds is ongoing, and thresholds marked as provisional may change.
