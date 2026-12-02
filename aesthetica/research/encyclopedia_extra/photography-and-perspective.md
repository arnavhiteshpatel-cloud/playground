---
title: Photography and perspective - why the same face measures differently
category: photography
evidence_classes: [1, 2]
sources: [burgos_artizzu_2014, ward_2018, derakhshan_2023, bryan_2012, trebicky2016, cooper_banks_2018, vaca_2022, burke_sulikowski_2010, witkower_tracy_2019, parra_2019, hill_bruce_1996, prantl_2017, thornton_2024, wolfe_2020, merkle_2022, mediapipe_facemesh_v2_card, shih_2019, rathgeb_2020_prnu, jenkins_2011, apple_selfie_mirror]
related_measurements: [nasal_width_mm, nose_to_face_width_ratio, fwhr, facial_index, canthal_tilt_deg, upper_third_proportion, facial_asymmetry_index]
last_reviewed: 2026-12-02
---

# Photography and perspective: why the same face measures differently

A photograph flattens a three-dimensional face onto a plane. How that happens depends on where the camera is, how the head is turned, the expression and the light. These effects are often as large as the real differences between people, so Aesthetica measures them and accounts for them before saying anything about the face.

## Camera distance, not lens, causes perspective distortion

Perspective depends only on the **camera position**. Zooming, changing lens or cropping changes scale and resolution but not proportions: crops of two photos taken from the same spot are the same apart from sharpness [burgos_artizzu_2014]. What matters is the distance between camera and face.

Parts of the face closer to the camera are magnified more than parts further away. At arm's length the nose is several centimetres closer to the lens than the cheeks and ears, so it is enlarged relative to face width:

| Camera-to-face distance | Approximate apparent increase of nose width relative to face width |
|---|---|
| 0.3 m (selfie) | about +25-31 % |
| 0.5 m | about +15-19 % |
| 1 m | about +8-10 % |
| 1.5 m | about +5-6.5 % |
| 2 m | about +4-5 % |

These figures come from the project's own pinhole-camera calculation, which reproduces the published finding of roughly 30 % nasal-width enlargement at 12 inches [ward_2018]. Smartphone experiments show a similar stretch of the midface at close range [derakhshan_2023]. Close-range photos are also rated less attractive than photos of the same people taken further away [bryan_2012], and short focal lengths used at close range make faces look less sex-typical [trebicky2016]. Part of the "selfie look" is also a viewing effect: a close-range photo looks most natural when viewed from close up [cooper_banks_2018].

**What Aesthetica does:** it estimates camera distance from the size of the iris and the focal length (from EXIF data where available) and reports the predicted nose magnification. Ratios that are sensitive to distance get larger uncertainty and lower reliability when the camera was close, and the report recommends retaking from about 1.5-2 m.

## Head pose

- **Pitch (chin up or down)** changes vertical proportions and the apparent tilt of the eye corners: in clinical photos, tilting the head 15° down or up moved the measured brow height by several millimetres [vaca_2022]. Head tilt also changes how people judge a face: a slightly lowered chin can look more feminine or more dominant, a raised chin more masculine [burke_sulikowski_2010][witkower_tracy_2019].
- **Yaw (turning)** makes the near half of the face look wider; even a few degrees produce apparent asymmetry. Symmetry is therefore computed after removing head rotation.
- **Roll (tilting sideways)** is removed exactly in 2D, but large roll degrades landmark accuracy [mediapipe_facemesh_v2_card].

## Expression

Smiling widens the nose base by several millimetres [parra_2019] and changes the eyes, cheeks and mouth. Squinting, raised brows and an open mouth affect other regions. Aesthetica reads the expression from the landmark model and withholds measurements that the expression invalidates.

## Light

The direction of light changes how the shape of a face is perceived [hill_bruce_1996]. Overhead light deepens shadows under brows and eyes; side light exaggerates texture and asymmetry. Clinical photography uses two diffuse lights at about 45°, slightly above eye level [prantl_2017]. Aesthetica estimates the light direction and lowers reliability for regions affected by harsh shadows.

## Lens correction, beauty modes and editing

Phones apply lens and face-aware corrections, especially to ultra-wide and front cameras [shih_2019], and many apps smooth skin or reshape features [rathgeb_2020_prnu]. Front-camera photos may also be mirrored [apple_selfie_mirror]. Aesthetica flags signs of editing as "suspected" indicators; it never measures on images it has altered generatively.

## A good analysis photo

Clinical guidelines and identity-photo standards converge on similar advice [thornton_2024][wolfe_2020][merkle_2022]:

1. Rear camera, at eye level, about 1.5-2 m away; zoom or crop rather than moving closer.
2. Head level and facing the camera; relaxed neutral expression, lips closed, eyes open.
3. Soft, even light from the front; no strong overhead or side light.
4. Hair off the forehead, brows and ears; no glasses.
5. The unedited original file, with beauty and portrait modes off.
6. Several photos (or a short video) rather than one: the same person varies a lot from photo to photo [jenkins_2011].
