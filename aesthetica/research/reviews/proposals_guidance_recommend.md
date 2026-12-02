# Proposals from the Guidance & Recommendation Engine team (2026-12-02)

Changes we need in modules/registries we do not own. Each item names the owner, the problem, the evidence and
the proposed change. Nothing here has been edited by us.

## Coordinator / Core engine (`pipeline.py`, `docs/ARCHITECTURE.md`)

1. **Pass the input summaries to the recommendation stage.** `pipeline.analyze` calls
   `recommend.generate(measurements, regions, assessment, a_opts)`. Photo observations (lighting, pose, glasses,
   hair coverage, expression, camera distance — 39 of the 44 computable observation keys) need the per-input
   entries. Today `guidance.generate` registers `inputs_json` for the *same* `measurements` list object
   (`recommend.register_inputs`, thread-local, identity-checked so a stale context is never used), which works
   but is implicit. Proposed: `recommend.generate(measurements, regions, assessment, a_opts, inputs_summary=inputs_json)`
   (the keyword is already supported).
2. **Run guidance also when no face is usable and in photo-lab runs.** Guidance is only called when a usable face
   exists and scoring is on, so "no face / face too small / unreadable / several faces" never yields retake
   guidance, although `guidance.generate` handles these (P0 blocking items). Proposed: call it for every
   analysis (it needs no measurements; `explain()` ranks with registry pseudo-measurements when the list is empty).
3. **Contract additions (§4 `guidance`).** Items carry extra fields used by the app: `id, scope ("input"|"analysis"),
   input_ids, factor, priority_class (P0-P4), measured (what was measured in this photo, with uncertainty),
   target (target setup), quantified, confidence, detection, blocking, informational, show_in_retake (top 3,
   spec e.1 rule 2), benefit {score, share, measurements, regions}, caveats`. The machine-readable
   **capture plan** is attached to the last item (`factor: "protocol"`, key `capture_plan`); proposed: promote it
   to a top-level result key `capture_plan` (also available as `aesthetica.guidance.capture_plan(...)`).
4. **Contract additions (§4 `recommendations`).** Extra fields: `section (suggested|more|learn_more|safety),
   visible, rank, score, registry_title, personalised, risk_level, stylist_script, caveats, related_articles,
   conflicts_resolved, preference_notes, fired_on_uncertain_observation`; `confidence` is an object
   `{label, value, rule, observation_strength}`. Proposed: document them in §4.
5. **User preference keys.** `options.user_prefs` accepts any observation-vocabulary user key or its alias
   (`budget, maintenance, goal, makeup_interest, facial_hair_openness, photo_purpose, appearance_distress,
   cultural_grooming_constraints, interest_in_procedures, procedure_topic_requested, reported_practices, ...`,
   list in `registry/observation_mapping.yaml`) plus `show_all_styling_options` and `max_visible`. The app's
   questionnaire should use these names.
6. **Copy `QualityReport.region_penalties` into the input JSON** (`inputs[].quality.region_penalties`). Guidance
   currently parses the per-issue penalty from the `region_reliability` reason strings
   (`"<issue_id> (<detection>, -<p>): ..."`); a structured field is safer (quality team proposal §8.1 agrees).

## Quality & segmentation team (`engine/aesthetica/quality`, `segment`)

7. **Pitch wording bug.** `quality/view.py` line ~95: `f"Head tilted {'up' if pitch > 0 else 'down'} ..."`, but the
   geometry convention (engine README, `pose.conventions`) is **pitch + = chin down**. The impact text is inverted.
8. **Metrics needed for 37 unmappable observation keys** (see `registry/observation_mapping.yaml`, `needs:`):
   hair-mask geometry (top extent above landmark 10, width at temple height, lowest point vs jaw/shoulders →
   `hair.volume_top/_sides`, `hair.length`), hairline contour (`hairline.recession`, `upper_third_proportion`),
   hair colour stats (`hair.grey_proportion`), background edge density/entropy (`photo.background_clutter`),
   hair–background ΔE (`photo.hair_background_separation`), clothes-mask colour vs skin/background and FFT pattern
   energy (`clothing.*`), spatial skin-chroma variation (`photo.mixed_lighting`), jaw–neck edge contrast
   (`jaw.definition_visibility`, `posture.jaw_neck_separation`), lens glare and frame geometry (`glasses.*`),
   brow polygon contrast/density (**person-relative only**, see 10), cheekSquint and mouthPress in the
   expression `scores` (Duchenne marker, lip press — today taken from the top-8 blendshapes).
9. **Skin upstream metrics** (`skin.texture_index`, `skin.tone_evenness`, `skin.infraorbital_darkness`) are
   consumed by the measure registry but not produced; when added they must be person-relative (normalised by the
   person's own median skin colour / luminance) to pass our fairness gate (reviewer F-06).

## Measurement team

10. **Fairness of contrast/eyelid descriptors.** `brow_to_lid_distance_ratio` is a fine descriptive measurement,
    but it must not be compared against a population cutpoint to produce "low upper-lid show" (monolid/hooded
    eyes are ethnically typical). We no longer derive `eyes.upper_lid_show` from it (self-described only).
11. **Hairline estimate** (`upper_third_proportion`, `forehead_height_mm`) — needed by `forehead.visible_height`.

## T10 (recommendation registry / vocabulary)

12. **Normative titles** (reviewer F-05): we display `policy.yaml: title_overrides` ("Optional idea: ...", "Frame idea
    (convention): ...") for 14 face-shape rules; please reword the registry titles from "balance X" to "if you
    want ..." so the registry itself is neutral.
13. **Cutpoints and bins** (F-05/F-08): harmonise quartile vs tertile wording; adopt T6 bins for
    `photo.camera_distance` (0.7 / 1.2 m) and `photo.face_resolution` (90 / 180 px), which the engine already uses.
    `photo.lighting.side_imbalance` cutpoints 1.2/1.6 are an L* ratio (≈ 0.8/2.0 stops of linear luminance) while
    the quality detector and T6 use linear luminance (0.6 stops = ratio 1.5); we use 0.6/1.2 stops.
14. **"reliable" measurability** (F-07): rename to "automatic (unvalidated)"; we cap such keys at 0.95 and apply
    T6's R/M/S class where it is lower.
15. **`eyes.upper_lid_show` → requires_user_input**; contrast keys (`brows.contrast_with_skin`,
    `face.eye_region_contrast`, `lips.colour_contrast`) → person-relative definitions (F-06).
16. **`photo.step_back_and_zoom` fires on `photo.lens_focal_equiv: wide` alone.** The vocabulary itself notes that
    focal length does not distort shape — a wide lens at 2 m is fine. Proposed: `triggers_any: [camera_distance:
    near]` or AND the lens key with `camera_distance: near|medium`.
17. **`hair.recession_close_crop_option`** (F-20): default to male presentation or reword for diffuse thinning
    with a dermatology referral first (currently cannot fire: recession/scalp keys are unmappable).
18. **General-tip flag.** Rules the development audit finds firing for most inputs are shown as general tips
    (`policy.yaml: general_tip_rules`, decided on dev faces, threshold 0.5). A registry field
    `scope: general_tip | personalised` would make this explicit.

## Validation team

19. **Guidance usefulness (spec V10)**: test whether following the top-ranked guidance item reduces measurement
    error more than following a lower-ranked one (paired retakes); the EV ranking uses the anatomy team's
    DEV sensitivity curves and the quality team's heuristic region penalties.
20. **Observation calibration set**: stratified by sex presentation, age and ancestry, to replace the 34-face
    synthetic dev distribution behind the 10th/90th-percentile cutpoints.
21. **Template quirk** (T10): `skin.daily_broad_spectrum_sunscreen` reads "You reported using sunscreen
    {key:user.sunscreen_use}{observation}." The engine renders `{observation}` as empty for rules triggered only by
    answers; please drop the placeholder there.
22. **Measurement attenuation fields** (measure team, pending): the recommendation stage reads `attenuated: true` with
    `attenuation_policy` (also accepts `policy` / `grading`) = `not_graded` (no observation) or `widen` (SD x
    `widen_factor`, else 1/`gain`, else 2). Please confirm the final field names in measure/README.
