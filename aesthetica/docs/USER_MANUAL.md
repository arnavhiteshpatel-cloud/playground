# Aesthetica User Manual

This manual describes what the app does as implemented in engine 0.1.0 / methodology
`aesthetica-methodology-0.1.0`. Where the current app screen is still being finished, this is marked
**TODO(final UI)**. Where a number depends on the second validation round, it is marked **TODO(final numbers)**.
Installation is covered in [INSTALL.md](INSTALL.md) and privacy in [PRIVACY.md](PRIVACY.md).

---

## Contents

0. [Before you start (please read)](#0-before-you-start-please-read)
1. [The window at a glance](#1-the-window-at-a-glance)
2. [Analyze: running an analysis](#2-analyze-running-an-analysis)
3. [How to take good photos](#3-how-to-take-good-photos)
4. [Capture: the guided camera](#4-capture-the-guided-camera)
5. [Several photos, profile photos and video](#5-several-photos-profile-photos-and-video)
6. [Reading the report](#6-reading-the-report)
7. [What the numbers mean and don't mean](#what-the-numbers-mean-and-dont-mean)
8. [Photo Lab](#8-photo-lab)
9. [Style Lab (simulations)](#9-style-lab-simulations)
10. [Library: browse, compare, delete](#10-library-browse-compare-delete)
11. [Export](#11-export)
12. [Encyclopedia](#12-encyclopedia)
13. [Settings](#13-settings)
14. [Reference: labels used in the app](#14-reference-labels-used-in-the-app)
15. [A note on well-being](#15-a-note-on-well-being)

---

## 0. Before you start (please read)

Aesthetica measures what a camera can see of a face, says how sure it is, and explains how the photo itself
changes the result. It also estimates how one specific rater panel would most likely have rated the face. Keep
these points in mind:

* **Photos change faces.** Camera distance, lens, head angle, light, expression and phone processing change the
  measured proportions, sometimes by more than the real differences between people. Much of the report is about
  this.
* **The estimate is about a panel, not about you.** It says where a particular group of mostly young online raters
  would probably have placed this face among about 100 studio-photographed young adults of the sex presentation
  you choose. Other people and cultures may disagree, and individuals disagree with the panel average a lot.
* **Nothing here is medical.** No output is a diagnosis or a health, weight or treatment assessment.
* **Only adults who agreed.** Each session asks you to confirm that the person is an adult (18+) who has
  consented. Aesthetica does not try to estimate age.

---

## 1. The window at a glance

The sidebar has three groups:

| Group | Item | What it is for |
|---|---|---|
| Analysis | **Analyze** | Add photos or videos and start an analysis |
| | **Capture** | Guided camera for taking analysis-quality photos |
| | **Library** | All your analyses: open reports, compare, delete |
| Labs | **Photo Lab** | Compare how several photos of the same person *present* (no scoring) |
| | **Style Lab** | Labelled simulations (hair colour, glasses, facial hair, brows, educational warps) |
| Reference | **Encyclopedia** | Offline articles behind the analysis |
| | **Settings** | Engine, defaults, capture, storage, privacy |

The bottom of the sidebar shows the engine status (green = running, grey = idle and started on demand, orange =
restarting, red = unavailable).

Keyboard shortcuts: **⌘N** new analysis · **⌘O** open photos or videos · **⌘↩** start the analysis · **⌘.** cancel
a running analysis · **⌘E** export the open report · **⌘⌫** delete the selected analysis · **⇧⌘L** Library ·
**⇧⌘K** Capture · **⌘,** Settings · **Space** take a photo (in Capture).

---

## 2. Analyze: running an analysis

### 2.1 Adding photos and videos

Drop files onto the dashed area, use **Choose Files…** (⌘O), or go to **Use Guided Capture**. Accepted types:

* photos: JPEG, PNG, HEIC/HEIF, WebP, TIFF;
* videos: MOV, MP4, M4V.

Other files are skipped with a message. All files should show **the same person**; the engine does not check
identity (section 5.3). Click a thumbnail to select it, then use **Remove Selected**, the × on a thumbnail, or
**Clear All**.

One good frontal photo is enough for an analysis. Adding ¾ and profile photos, or a slow head-turn video, gives
more measurements (profile angles, jaw/chin projection) and a 3D reconstruction.

### 2.2 Reference norms (sex presentation)

Choose **Female**, **Male** or **Unspecified**. **You choose this; Aesthetica never infers it from the photo.** It
does only two things:

1. It picks which reference faces and which fitted model the overall estimate uses. The model was fitted
   separately for the female and male reference faces of the rated panels.
2. It picks which reference faces the descriptive measurement positions are compared with ("between the 25th and
   75th percentile of the 48 female reference faces …").

With **Unspecified**, the engine **withholds the overall score** and also **leaves out the reference
positions**. You still get every measurement with its uncertainty, the photo-quality report, the retake guidance
and the general recommendations. The estimate is defined only against a same-sex-presentation reference, and
guessing your sex from the photo is ruled out by design. If you want both views, run the analysis twice, once with
each reference.

> The current Analyze screen says "Unspecified" uses pooled reference ranges where available. The engine does
> not do that: it gives no reference positions for Unspecified. **TODO(final UI)**

### 2.3 Budget and Maintenance

Your budget tolerance (No preference / Low / Medium / High) and the upkeep time you are willing to spend. They
change how recommendations are ranked: costly or high-maintenance items move down. They also set the filters in
the **Advice** tab. "No preference" counts as medium for ranking. They do not affect measurements or the score.

### 2.4 Performance

Sets how many *test-time-augmentation* (TTA) passes the landmark detector makes per photo. The detector is run on
slightly shifted, scaled, rotated, brightened and mirrored copies, and the spread of the results is used as
landmark uncertainty.

| Setting | Passes | Use |
|---|---|---|
| Fast | 1 | Quick look. There is no landmark-scatter information, so measurement uncertainty is less complete. |
| Balanced (app default) | 4 | Everyday use. |
| Thorough | 8 | Best uncertainty estimates. The engine's own default, and the setting used in validation and calibration. |

For an analysis you care about, use **Thorough**. The validation and the uncertainty-inflation factors were
measured at 8 passes. Going above 8 gave little extra accuracy at twice the cost.

### 2.5 The consent check

The first time you start an analysis (or a Photo Lab comparison) in a session, a sheet asks you to tick:
*"The person in these photos is an adult (18+) who has consented to this analysis."* You are asked once per app
session. The answer is not stored, and no age estimation is done (decision D-014). **Cancel** stops the action.

### 2.6 Progress and cancelling

After **Analyze**, the panel shows the current stage, a percentage, the elapsed time and the stages already
completed. For each input the stages are: load → detect (landmarks with TTA) → geometry (pose, camera, distance)
→ segment (hair/skin/clothes masks) → quality → measure. Then, for the whole analysis: 3D reconstruction → fusion
(combining inputs) → assessment → guidance → recommendations → report files. For videos, a screening stage comes
first.

**Cancel** (⌘.) stops the analysis between stages and no result is saved. The entry stays in the Library marked
*Cancelled*, still holding the copied photos, until you delete it. Failed analyses are kept the same way, with
the error message. If the engine does not stop within about 10 seconds, the app restarts it so that the next
analysis is not stuck.

When it finishes, the analysis opens in the **Library**. On the 4-core Linux development machine, one photo took
about 19 seconds at 8 passes. Times on Apple Silicon have not been measured.

### 2.7 What happens to your files

Your photos and videos are **copied** into a new folder of the library
(`~/Library/Application Support/Aesthetica/library/<id>/inputs/`) and the engine analyses the copies. Your
originals are never changed. Details: [PRIVACY.md](PRIVACY.md).

---

## 3. How to take good photos

Good photos matter more than anything else you can do. They do not change your face; they reduce the camera's
distortion of it and the uncertainty around every measurement. The advice below follows the project's photography
specification (`research/photography/ROBUSTNESS_SPEC_DRAFT.md`, parts e and f) and the targets the engine's
retake guidance uses.

### 3.1 The standard setup

| What | Do this | Why |
|---|---|---|
| **Distance** | Camera **1.5–2 m** from your face. Use the phone's **rear camera at 2x–3x** (or 1x and crop). Avoid arm's-length selfies. | Perspective depends on distance, not on the lens. Close up, the middle of the face looks bigger relative to its outline. The modelled nose-width-to-face-width bias is about +25–31 % at 0.3 m, +15–19 % at 0.5 m, +8–10 % at 1 m and +4–5 % at 2 m, compared with a distortion-free view. The engine warns below 1.2 m and recommends a retake below 0.7 m. |
| **Height** | Lens at **eye height**; phone upright and not tilted. | A camera below the eyes lengthens the lower face; above, it shortens it and tilts the eye corners. |
| **Head** | Face the lens squarely and keep your head level. If it helps, imagine the top of the ear canal and the lower eye rim on one horizontal line. | Turning by a few degrees changes width ratios and every left/right comparison. Tilting up or down changes vertical proportions. |
| **Light** | Face a window (no direct sun), or two similar lamps left and right at about 45°, slightly above eye level. No light only from overhead, no bright window behind you. | One-sided or top light changes how contours, skin and the eye area look. Backlight under-exposes the face. |
| **Expression** | Neutral: lips closed, teeth lightly together, relaxed forehead, eyes open, looking into the lens. | A smile widens the mouth and nose and moves the cheeks. Raised brows move brow-based measures. |
| **Hair, glasses, hat** | Hair back so the forehead, hairline, ears and jawline are visible. Glasses and hat off. | Covered regions become "not measurable". Lenses change apparent eye size, and the frames hide the eye corners. |
| **Camera app** | Normal **Photo** mode. Turn off Portrait mode, beauty or retouch modes and filters. Tap to focus on the eyes; use a 3-second timer or burst. | Portrait mode blurs hair and jaw edges. Beauty modes smooth skin and may reshape the face. |
| **The file** | Use the **original camera file** (AirDrop, or export "original"). Do not crop or edit it, do not send it through messaging apps, do not use screenshots. | The engine reads the focal length from the photo's metadata (EXIF). Perspective/pose correction and numeric camera distances are only used when this metadata is present and trustworthy. Cropping, editing apps, screenshots and messengers remove it or make it untrustworthy, and add compression. |
| **Framing** | Head and top of the shoulders, face centred, only you in the frame. | Faces near the edge of a wide frame are stretched. Other faces make the subject ambiguous. |
| **Background** | Plain, at least 30 cm behind you. | Helps the hair and silhouette segmentation, especially for profiles. |

If you can only take a handheld selfie: arm fully extended, phone at eye level, centred, neutral expression. The
report will then say that perspective-sensitive measurements are biased, and by roughly how much.

### 3.2 Which views to take

Rotate your **whole body or chair**, not just your head. Tape marks on the floor at 45° and 90° help. Keep the
camera fixed.

| View | Target | What it adds |
|---|---|---|
| Frontal (take a few) | facing the lens, 0° | Most measurements; the only view used for the overall estimate (head turned ≤ 20°) |
| ¾ left and ¾ right | about 45° | Helps the 3D reconstruction (facial convexity, nasofacial and nasomental angles) and the consistency checks. Frontal measurements are not taken from views turned 35° or more. |
| Profile left and right | 90° (85–95°), head level | Profile measurements: nasolabial, nasofrontal and mentolabial angles, facial convexity, E-line and S-line lip positions, chin projection, cervicomental and lower-face/throat angles, forehead inclination |
| Optional: frontal smile | 0° | Smile-related measurements only |

### 3.3 Head-turn video

With the camera fixed at eye level about 1.5 m away: start in left profile and turn slowly to right profile over
about **12–18 seconds** with a neutral face, then do a slow small nod. Slow turning (about 10–15° per second)
keeps motion blur low. The engine screens the clip and picks up to 8 informative frames (section 5.4).

> The **Capture** screen records 18 seconds when it follows a personalised plan from a previous analysis, but
> only about 7 seconds in its standard sequence. For the standard sequence, turn slowly anyway or record the video
> with your phone. **TODO(final UI)**

### 3.4 What each photo problem does (summary)

| Problem | Typical effect | What the engine does |
|---|---|---|
| Too close (< 1.2 m) | Nose and central face enlarged relative to the outline; face looks narrower | Warns. With trusted EXIF it can correct interior proportions; outline widths are only corrected at close range; uncertainty widened |
| Head turned | Width ratios and asymmetry measures shift | Pose estimated with uncertainty; frontal measures excluded when the head is turned too far |
| Head tilted up/down | Vertical thirds and the canthal tilt change | Same as above |
| Smile, open mouth, raised brows, closed eyes | Lip, nose, cheek, brow and eye measures change | Expression detected; affected measures downgraded or excluded |
| Hair, glasses, hand over the face | Region hidden | Region marked low/unusable; its measurements become "not measurable" |
| Side, top or back light | Contours, skin and exposure change | Light direction estimated; skin and contour reliability lowered |
| Blur, noise, compression, low resolution | Less precise landmarks and skin detail | Measured; landmark precision and skin reliability lowered |
| Beauty filter or editing | Skin smoothed, maybe reshaped | Indicators only (editing-app metadata, smoothing). **Reshaping (liquify) is not detected** |

[PHOTOGRAPHIC_ROBUSTNESS.md](PHOTOGRAPHIC_ROBUSTNESS.md) has the full detail and the validation numbers.

---

## 4. Capture: the guided camera

**Capture** (⇧⌘K) uses your Mac's camera: built-in, external, or an iPhone via Continuity Camera. Apple Vision
checks each frame (about 15 per second) and tells you what to change, one instruction at a time. Examples: "Turn
your head slightly to your left (about 6°)", "Lower your chin slightly (or raise the camera to eye level)",
"Level your head", "Move back … at least 0.9 m reduces close-range distortion", "Your face is too dark. Face a
window …", "Lighting is uneven …", "More than one face is visible …", "Hold still — looks good."

**Standard sequence.** With no earlier analysis, the screen offers five photos: **Frontal**, **¾ view left
side**, **¾ view right side**, **Profile left side** and **Profile right side**. The targets are 0° (tolerance 5°),
±35° (tolerance 10°) and ±80° (tolerance 15°).

**Personalised plan.** After an analysis, the engine's retake guidance includes a capture plan. When one exists,
the Capture screen shows "Personalised plan from your latest analysis" with a checklist. It lists the views that
analysis still needs (required ones first, each with its target angle and status) and applies the plan's
tolerances: pose, minimum distance, resolution, hold time, lighting balance. **Use the standard sequence instead**
returns to the five default views.

Face detection is unreliable near profile, so profile views use a **3-second timer**. With **Auto-capture when
ready** on, a photo is taken automatically once the frame has been ready for the hold time (default about one
second). Otherwise press **Capture** or Space. After each photo, the engine's quick check (no TTA) lists any
quality issue it sees. An optional **head-turn video** row appears when you enabled it in Settings or the plan
recommends it. With a plan, the recording lasts 18 seconds and follows the plan's instructions; without one, it
lasts 7 seconds with the default text ("about 6 seconds"). That is faster than recommended in section 3.3, so turn
slowly. When you are done, **Analyze N captures** sends them to the Analyze screen.

Good to know:

* The camera-distance estimate during capture is approximate. It assumes a 63 mm pupil spacing and the camera
  field of view set in **Settings → Capture** (default 70°; Mac cameras are typically 65–80°). Without a plan the
  capture screen aims for at least 0.9 m and suggests 1–1.5 m. A plan uses the engine's distance limits; the
  engine's retake guidance aims for 1.5 m (section 3.1).
* A Mac's built-in camera at desk distance is closer than ideal. A higher-resolution camera (for example an iPhone
  via Continuity Camera) placed further away gives more precise measurements.
* **Mirror preview** flips only the preview, not the saved photo.
* If "raise/lower your chin" points the wrong way on your Mac, switch on **Invert up/down guidance**. The pitch
  sign of Apple Vision has not been verified on real hardware. **Show sensor values** shows the raw angles.
* Captures are saved in `~/Library/Application Support/Aesthetica/captures/` until you **Discard captures** or
  **Delete All Data**.

---

## 5. Several photos, profile photos and video

### 5.1 Each input is analysed on its own first

Every photo (and every selected video frame) gets its own landmarks, pose, quality report and measurements.
Nothing from one input influences another's landmarks.

### 5.2 How inputs are combined (fusion)

Measurements are then combined **per measurement**, never by averaging scores:

* Frontal measurements use frontal and near-frontal inputs. Profile measurements prefer a true profile photo,
  then the multi-view 3D reconstruction, then oblique views.
* Inputs whose value is "not measurable" are left out with their reason. Lower-reliability inputs get less weight.
* Near-identical inputs (the same file twice, neighbouring video frames, the same pose) are treated as
  **correlated**, so they do not make the interval narrower than one photo would. The same photo submitted twice
  gives exactly the same uncertainty as once.
* An input that disagrees strongly with the others (with at least 3 inputs) can be excluded as an outlier. The
  report then names it and the likely reason, for example "photo 4 … deviates most …; likely due to pitch +15 deg
  (others ~−1 deg)". With only two disagreeing inputs, nothing is excluded, but the disagreement is flagged and
  the interval widened.
* Honest result: in development tests (renders of one head), fusing several near-frontal photos was not more
  accurate than the single frontal photo for the typical measurement. In the independent v2 validation, fused
  values had a lower error than the typical single photo (median 1.30 vs 1.66) but a higher error than the best
  single photo. Fusion protects you from relying on a worse photo and shows where photos disagree. It is not a
  precision multiplier. **TODO(final numbers)**

The overall estimate uses the eligible frontal photos and averages *their predictions*; the spread between photos
is added to the uncertainty.

### 5.3 "Same person?" check

If one input's measurements disagree with the others across the board, the report suggests checking that it shows
the same person, the same neutral expression and a comparable pose. This is **not** face recognition. Its
thresholds are uncalibrated, and it only flags; it never excludes.

### 5.4 Video

The engine screens the clip at reduced resolution (at most 6 frames per second, at most 240 frames), tracks the
face and scores each frame for sharpness, motion, expression, exposure, temporary occlusion (for example a hand)
and pose. It then picks **up to 8 frames** that cover different views: frontal, oblique 15–30°, three-quarter
35–55°, profile-ish ≥ 65°. It avoids near-duplicates, blur and non-neutral expressions. Every chosen frame gets a
plain-language reason ("Best frontal neutral frame; …", "Complementary view: three-quarter view …") and every
rejected one a rejection reason. Only the chosen frames are decoded at full resolution and analysed fully. A
profile bin is rarely filled, because the landmark model loses the face beyond about 60–70°; take separate
profile photos if you want profile measurements.

### 5.5 Profile photos

A true side photo is handled by a separate **profile module**. The face-landmark model does not work in true
profile, so the profile module traces the head's silhouette (via segmentation) and finds soft-tissue points on it
(nasion, nose tip, subnasale, lips, chin, neck). It refuses frontal and ¾ photos by itself. Views between about
35° and 53° are used for neither frontal nor profile measurements. Absolute millimetre values from profiles need a
known scale and are not reported; ratio versions are.

### 5.6 3D reconstruction

From all usable views, the engine fits a 478-point face mesh in millimetres. With a single photo, the depth comes
from an average-face model ("single-view prior"). With views spread over at least 30° of head turn, depth is
partly triangulated. Only three profile angles are ever taken from the reconstruction (facial convexity,
nasofacial, nasomental), and only when the views span at least 30°. All other measurements come from the photos
themselves.

---

## 6. Reading the report

Open an analysis in the **Library**. The header shows the title, a status badge, the date, the engine and
methodology versions and the reference norms used. The tabs are: **Overview · Regions · Findings · Photo ·
Advice · Explorer · 3D · Appendix**.

### 6.1 Status

| Status | Meaning |
|---|---|
| complete | All stages ran and a score could be given |
| partial | A score was given, but some stage failed or some inputs could not be used (see Limitations) |
| qualitative_only | Measurements and observations, but **no score**: it was withheld, or only profile views were usable, or the run was quality-only |
| insufficient | No analysable face (no face, face too small, unreadable file …) with per-input reasons |
| failed | The engine reported a failure |

### 6.2 Overview

**Overall card.** Either the estimate or **"Score withheld"** with the reason. When there is an estimate you see:

* **"Estimated position relative to …"** with the rater panel. The number is on the scale *5 = the panel's median
  reference face; 1 point = 1 standard deviation of the panel-average ratings*. The display is limited to
  **3.0–7.0** (±2 SD). Results beyond that are reported as "above/below the reference panel's measurable range",
  because about 100 faces per sex cannot resolve finer positions. The text form is rounded to 0.5 (for example
  "≈ 4.0 (80% range 3.0–5.6)"), because the uncertainty is never smaller than about 0.6 points.
* **Likely range**: an **80 % interval**. It covers the uncertainty of the model, the difference between your photo
  and the studio reference photos, the measurement noise and your photo conditions.
* **Confidence label** (low / moderate / high) and **Basis** (which model, how many photos, which panels, and the
  model's held-out accuracy for the selected sex).
* **Reference percentiles**, separately per panel, for example "In the London panel (48 female reference faces),
  about 23 % of faces received a lower panel-average rating than this estimate." They are limited to 2–98 % and are
  never called population percentiles.
* **Individual raters' range**, for example "Individual raters … would typically place this face between 3.8 and
  5.5". This is how much *people* disagree. It is separate from the uncertainty of the estimate and does not shrink
  with better photos.
* **Tier probabilities**: a bar for every tier. They always add up to 100 % and are always shown.

**Tiers.** Aesthetica's own convention (decision D-012). The tiers are integer-rounding bands of the 5-centred
scale with neutral names. Community labels are shown alongside where one is defined. Offensive community labels
are never used, and no community label is attached to the two open-ended end bands.

| Tier | Score band | Share of reference faces (by construction) | Community label shown alongside |
|---|---|---|---|
| Lower part of the reference range | < 3.5 | bottom ~6.7 % | none |
| Below average | 3.5–4.5 | 6.7–30.9 % | LTN / LTB |
| Average | 4.5–5.5 | 30.9–69.1 % | MTN / MTB |
| Above average | 5.5–6.5 | 69.1–93.3 % | HTN / HTB |
| Very attractive | 6.5–7.0 | 93.3–97.7 % | Chadlite / Stacylite |
| Above the reference panel's measurable range | ≥ 7.0 | top ~2 % | none (higher community tiers cannot be resolved and are never assigned) |

How the tier is written: a single tier if its probability is at least 60 %; a boundary between two neighbouring
tiers if together they reach 80 %; otherwise "Most likely *X* (*P* %); plausible range *A* to *B*". With phone
photos the last form is the usual one, because the interval spans about four tiers.

**Uncertainty explanation.** The report names the largest source of uncertainty. It says "retake photos" **only**
when photo and measurement problems make up more than half of it. Otherwise it explains how narrow the estimate could
become even with perfect photos (about ±1.3 points for the female reference in a test run).

**Reliability card.** Inputs used, measured vs not measurable counts, photo quality label, view, camera distance
(only when known from trustworthy EXIF), and a reliability chip per facial region.

**Score components.** The parts the engine computed, each with its contribution in score points relative to a
reference-average face:

* *Holistic appearance (image model)*. This **is** the score when the appearance model is installed. It is one
  undifferentiated component: it responds to the whole photo (hair, grooming, expression, fullness, photographic
  style) and is never used to name a specific feature as a weakness.
* *Shape typicality* (closeness to the same-sex reference average shape), *Shape sex-typicality* (female
  reference only) and *Skin evenness* (female reference only). In appearance mode these are **explanatory only**
  (weight 0). They help you see what is going on, but they are not added to the score. Without the appearance
  model ("geometry mode"), typicality and sex-typicality *are* the score.

**Frameworks & tiers**, **Key findings** (one line per region), **Strengths**, **Most valuable improvements**
(high-priority recommendations, or the weaker points) and **Limitations** (everything the engine wants you to
know, including stages that failed).

### 6.3 Regions

One expandable block per facial region (overall, forehead, brows, eyes, nose, lips, chin, jaw, profile, …). Each
has a reliability badge, the number of measurements made, observations (for example "Facial index … 84.8 — between
the 75th and 95th percentile of the 82 female reference faces (descriptive position, not a judgement)") and the
measurement rows. A measurement row shows:

* **value ± SD**, and in details the **95 % interval**;
* **status**: *measured* (from the photo's landmarks); *corrected* (pose/perspective normalisation applied in
  conditions where validation showed it helps); *estimated* (with an assumed scale, an unvalidated fallback, or
  depth inferred from a single photo); *not measurable* (with the reasons; never filled in with a guess);
* **reliability**: high / moderate / low / unavailable. This is the worst of: precision, head pose, expression,
  quality issues, region reliability, landmark visibility and resolution. The reasons are listed;
* **evidence class** badge (E1–E5, section 14);
* badges **Corrected** (your landmark corrections changed it) and **Community** (community metric, never scored).

**All millimetre measurements are "not measurable" in this version.** The iris-based size scale failed validation
(the eye-open check let closed eyes through in some lighting, and the landmark model's iris is about 6 % too
large). It stays off until it is re-validated (decision D-013). Ratios and angles are unaffected.

### 6.4 Findings: strengths and improvement opportunities

**Strengths** are always the person's *relatively* strongest evidence-supported components, up to three, each
with its position: above, near or below the reference median ("Relatively strongest: …" when not above). They are
never invented praise. **Improvement opportunities** have a category filter:

| Category | What lands here |
|---|---|
| anatomy | A score component with a clearly negative contribution, described neutrally (for example "Shape on the less feminine side of the reference faces"). Never adiposity, symmetry or canthal tilt. |
| grooming | Skin evenness, but only when the photo conditions are comparable with the studio references |
| expression | A smiling photo |
| photography | Photo problems of moderate or higher severity (distance, light, pose, occlusion, filters, resolution, blur, exposure, noise, compression), and skin measurements that are "not comparable with the studio reference photos" |
| styling | Reserved category |

"Opportunities are not flaws." Many are about the photo.

### 6.5 Photo: photo-quality report and retake guidance

**Per input:** size, view, yaw/pitch, focal length (35 mm equivalent, and whether it came from EXIF, a fit or a
prior), camera distance (only with trustworthy EXIF), the estimated nose magnification from perspective,
expression, quality label (good / usable with limitations / limited / insufficient) and whether the input was used.
Then every issue, with:

* **severity** (info, minor, moderate, major, critical);
* **detection class**: *Measured* (a direct computation), *Reliable detection* (a model output or two agreeing
  cues), or *Indicator only*, shown as "Possible: …", which is a suspicion and never stated as fact;
* **evidence** (the numbers that triggered it), **affected regions** and **affected measurements**;
* **correction**: whether anything was corrected, and whether that correction is validated;
* **remaining uncertainty** and an **instruction**.

**Retake guidance** is a numbered list, most valuable first. Items marked **Based on your photo** are measured in
your photo ("Your face was turned about 6° (± 2°) toward your left") and say exactly what to do ("Turn your nose
about 5° toward your right shoulder …"). Items marked **Target setup** describe the standard to aim for ("Add side
(profile) photos"). Each lists what it would improve ("Improves 40 of 108 measurements …"). Amounts are given
only when the data support them: angles when they are clearly larger than their uncertainty, distances only with
trustworthy EXIF. They are rounded to 5° and 10 cm steps. Limitations of the engine itself, such as the missing
hairline model, are never blamed on your photo.

### 6.6 Advice (recommendations)

Optional suggestions, each based on something observed in your photos or on your stated preferences, with:

* **priority tier**: *high*, *optional* or *low confidence*. Low-confidence items rest on an uncertain observation
  and are only allowed for free, low-effort, fully reversible changes;
* **evidence class** (always shown; most styling rules are class 4 "community/professional convention");
* **cost** (when the basis is "indicative tier" it is the author's broad bracket, not a sourced price), **effort**,
  **maintenance**, **reversibility**, **risks**, **confidence** (that the change achieves its *presentational*
  aim, never a promised rating gain), **steps**, sometimes a "what to tell your barber/stylist" script, and links
  to Encyclopedia articles;
* "**General tip**" in the title when the rule fires for most photos (for example "step back and zoom in"). Such
  tips are not findings about you.

Filters: budget, maintenance and categories. About 6 items are visible by default. Educational medical, dental and
procedure material is never mixed into the suggestions; it is shown as "learn more" items, and only if you asked
for it.

Safeguards built into the engine:

* No rule fires on an "unknown" observation. Rules based on facial proportions need extreme values (beyond the
  10th or 90th percentile of the calibration faces) that still hold with at least 97.5 % probability after
  allowing for measurement uncertainty and for the perspective bias at the estimated camera distance. They also
  need head angles within 8°.
* Skin-contrast, skin-evenness, under-eye and eyelid observations are never computed against population
  cut-offs, because those would skew by skin tone or ethnicity. Until a person-relative method exists, these
  observations are "unknown", so no rule fires on them.
* Weight is never estimated from the face. Weight topics appear only if you ask for them.
* Several topics are **opt-in**: makeup, facial-hair changes, face-shape styling ideas, procedure education and
  weight information. If you report appearance-related distress, well-being support is pinned first and the list
  is shortened. If you report cultural or religious grooming practices, facial-hair, brow and makeup suggestions
  are hidden.

> The engine supports these opt-in answers, but the current app only lets you set **Budget** and
> **Maintenance**. Until it gains the other questions, the opt-in topics stay off, so your list will mostly hold
> photography and presentation suggestions. Rules written for one sex presentation appear only when you chose that
> presentation. **TODO(final UI)**

### 6.7 Explorer and manual landmark correction

The Explorer shows a photo with the face mesh, landmark **uncertainty circles** (about 95 % radius from the
landmark scatter) and the measurement construction lines, coloured by reliability. Zoom with pinch, ⌘+, ⌘− or ⌘0,
and pan by dragging. **View** switches between the original, the pose- and perspective-normalised version, and
both side by side. Select a measurement to see its definition, formula, sources and per-photo values (with the
reason when a photo was excluded). Some lines are drawn from the registry definitions and are labelled
"approximate", because the engine does not yet send exact drawing geometry.

**Correct landmarks:** turn it on, drag a misplaced point, then press **Recompute**. Corrections are saved in
`overrides.json` next to the analysis. The original result is never changed, and **Reset Corrections** removes
them.

> **Current limitation:** the engine does not yet implement recomputation. Recompute shows "Landmark correction is
> not available in the installed engine yet. Your corrections are saved and can be recomputed later." When it
> becomes available, corrected measurements will be marked **Corrected**, and a toolbar switch will toggle
> between the original and the corrected analysis.

### 6.8 3D

A rotatable 3D view of the reconstructed face mesh. Teal areas were observed in your photos; orange areas were
filled in from the statistical face model and may not resemble you. A permanent banner says
**"Reconstruction — not a 3-D scan"**. It is for orientation only, not for measuring, and never medical-grade. With
one photo, all depth comes from the average-face prior. Controls: Mesh, Wireframe, Colour by observation, Flip
vertical.

### 6.9 Appendix

A sortable, filterable table of every measurement (filter by region, by minimum reliability, include
not-measurable ones, corrected only), a chart of relative uncertainties (the largest 20), and **Versions &
provenance** (engine, methodology and registry versions, model hashes).

---

<a id="what-the-numbers-mean-and-dont-mean"></a>

## 7. What the numbers mean and don't mean

**What the overall number is.** An estimate of where a *named rater panel* would place the *average rating* of
this face among *that panel's reference faces* of the sex presentation you chose. The panels:

* **London** (Face Research Lab London Set): 48 female and 52 male adult faces aged 18–54 (by the dataset's
  own labels, 69 of the full set's 102 faces are white), rated 1–7 by 2,324 adult online raters, mostly from the UK.
* **3DSK**: 50 female and 50 male faces aged 18–33 from a Central European source, rated by 200 raters per face
  sex.

They are studio photos of young adults, most of them white, rated by young online panels. Faces outside that
range (older, other ethnic backgrounds, other cultural contexts) get an extrapolation.

**How good the estimate is** (held-out tests on the reference faces; `docs/METHODOLOGY.md`):

* The selected model (an image embedding from the SigLIP model, plus a fitted regression) correlates **r = 0.65**
  with the panel average on faces it was not trained on (female 0.74, male 0.55). The mean absolute error is
  **0.60 points**.
* A **single person's** ratings agree with the panel average only at about **r = 0.52–0.61**. People really do
  disagree. Even a perfect model of the panel would match any one person only that well.
* The most likely tier matched the panel's actual tier for about **45 %** of held-out faces (49 % female, 41 %
  male). The actual tier was inside the displayed plausible range for about **95 %**.
* On a typical good phone photo the total uncertainty (1 SD) is about **1.1 points (female)** or **1.2 (male)**,
  so the 80 % interval is roughly ±1.4–1.5 points. Its largest single part (an SD of about 0.79 points) is the
  systematic difference between phone photos and the studio reference photos, which better photos cannot remove.
* The image model scored degraded copies of the same photo about 0.2 points lower on average. Photo quality leaks
  into the estimate; this is included in the interval but not corrected.
* No residual bias was detected by panel, sex, age band, ethnicity label or skin colour. With only 9–13 faces per
  non-white group, the audit is **inconclusive** for those groups. Absence of evidence is not evidence of fairness.

**What the number is not:**

* not a measure of worth, health, personality or dating outcome;
* not a property of the person (the same face gets different numbers from different photos);
* not a population percentile, and not anyone's personal opinion;
* not a target. The scale, its anchors (5 = median, 1 point = 1 SD), the tier names and every boundary are
  conventions chosen for readability, not scientific facts.

**About the measurements.** Every measurement is a property of the *photo's geometry* as seen by a landmark model,
with uncertainty. The reference positions ("between the 25th and 75th percentile of the reference faces") are
**descriptions, not ideals**. Aesthetica never scores faces against "golden ratios" or community "ideal ranges";
those claims are shown only for transparency, labelled as community conventions (evidence class 4 or 5). Facial
fullness (adiposity), symmetry and canthal tilt are **descriptive only**: never scored, never listed as a weakness,
never used to trigger a recommendation (decision D-015).

### 7.1 When the score is withheld

The engine shows "Score withheld" with the reason instead of a number when:

1. **Reference norms are "Unspecified"** (section 2.2).
2. **No photo qualifies for scoring.** A photo qualifies only if the head is turned at most 20° from the camera,
   tilted up or down at most 20°, the eyes are not closed, the photo's quality label is not "insufficient", and
   there is no *critical* image-integrity problem. Smiles are allowed but add uncertainty.
3. **The model in use is not valid enough for that sex.** Its held-out correlation must have a 95 % lower bound of
   at least 0.20. This rules out the male geometry-only model, so **without the appearance model file, male scores
   are always withheld**.
4. **The 80 % interval would be wider than 3.2 points**, which would cover most of the displayable range. This
   happens, for example, with male estimates from smiling photos taken at close range.
5. **The methodology parameter file is missing.**

Also: no score is given when no face could be analysed (status "insufficient"), when only profile views were
usable, and in Photo Lab, which never scores. In all withheld cases, the measurements, photo report, guidance and
recommendations are still shown.

---

## 8. Photo Lab

Compare how several photos of **the same person** present: light, lens distance, pose, expression, quality. Drop
2–8 photos (photos only), then **Compare Photos**. The consent check applies. Each photo gets a card with its view,
yaw, camera distance (only with trustworthy EXIF), focal length, expression, quality label, its main issues and the
raw metrics. Photo Lab **never scores**, and its results are not saved to the Library. "This compares photos, not
people."

---

## 9. Style Lab (simulations)

Shows what a styling change *could* look like on one of your analysed photos. Pick an analysis, a photo and a kind
of simulation, set the options, then **Simulate**. The original and the simulation appear side by side.

**Every simulation:**

* carries a visible **SIMULATION** badge that cannot be turned off, with the line "Illustration only - not a photo
  of a real outcome" (or "Educational visualisation - not a prediction of any treatment" for geometry warps);
* also carries the label in the PNG file's metadata and in a JSON sidecar;
* is saved only in the analysis's `simulations/` folder. It never changes the photo, the result or anything else;
* is **refused as input** if you ever try to analyse it;
* changes no pixel outside the edited area (verified in every benchmark run);
* needs a photo with the head turned at most 50°;
* is deterministic: the same settings give the same image.

What the engine can simulate (`research/simulation/BENCHMARK.md`):

| Kind | Options | Limits |
|---|---|---|
| Hair colour | 20 natural and fashion presets or any colour; strength; grey fraction; ombré or roots; optionally beard and brows | Very dark → blonde looks wig-like (warning); short or sparse hair can tint the scalp |
| Glasses | 9 frame styles, sizes, 14 frame colours, finish, 8 lens tints (sunglasses), fit guidance | No ear model; no lens refraction or prescription effect |
| Facial hair | light or heavy stubble, short beard (≤ 8 mm), moustache, goatee, sideburns; "clean shaven" removes stubble only | **Full beards and removing a beard are not available**: they failed the realism benchmark |
| Brows | thickness, fill, tail length, arch, position, tint, one side only | Thinning is a compression warp, not hair removal |
| Makeup | lip tint, under-eye correction, brow tint | Subtle by design |
| Hairstyle (experimental) | add or remove volume on top and at the sides, extra length | No new cuts, fringes or shorter styles |
| Educational geometry warp | jaw width ±8 %, face width ±6 %, nose width ±10 %, lip fullness ±25 %, eye spacing ±6 %, chin (shown as chin height) ±10 % | A 2D picture warp only: no tissue, bone or lighting model; always side by side; never a prediction of a treatment |

The Style Lab builds its controls from the engine's own list of capabilities. Only the kinds, choices and
ranges the engine can actually render are offered. Items the engine has ruled out are listed under "Not offered"
with the reason (for example full beards). Educational and experimental kinds carry a badge. For the educational
warp you pick either a feature or a measured proportion of your analysis; proportions the warp cannot show give a
message listing the supported ones. **TODO(final UI)**: re-check this paragraph against the released app.

A simulation is an illustration, not a forecast. Real results depend on hair texture, growth, skill and many other
things.

---

## 10. Library: browse, compare, delete

* The list shows a thumbnail, the title, the date, the status, and a **Corrected** badge when you made landmark
  corrections. **Search** filters the list.
* Right-click an analysis for **Show in Finder** and **Delete…**.
* **Compare…** puts two completed analyses side by side. A prominent caveat explains that differences may be
  photographic: camera distance, lens, pose, expression, light and processing all change measured values. The
  app lists capture-condition differences it detects (head yaw differing by more than 5°, different estimated
  distances, different expressions). Per measurement it highlights only differences larger than the combined
  uncertainty (|difference| ÷ combined SD > 1.96). **Only show differences larger than the combined uncertainty**
  hides the rest. Even a highlighted difference may come from the photos.
* **Delete** (⌘⌫) permanently removes that analysis's folder: the copied photos, results, corrections, exports and
  simulations. **Settings → Privacy → Delete All Data…** removes everything.

There are no notifications, streaks or leaderboards.

---

## 11. Export

With a report open, press **⌘E** or **Export…**. Choose:

* **Format**: **PDF** (A4), **HTML** (one self-contained file that loads nothing from the internet) or **JSON**
  (the structured result, format `aesthetica.export/1`, with resolved citations);
* **Include photos and landmark positions** (default from Settings; off unless you changed it);
* **Include camera metadata (EXIF)** (default off).

Then choose where to save. The PDF and HTML contain an overview (score with interval and tier probabilities, or
"Score withheld"), photos with landmark overlays if included, per-photo quality, retake guidance, regional
measurement tables with evidence classes, recommendations, limitations, methodology and versions (with model
SHA-256), a privacy statement and the resolved sources. Missing sections say "Not available" and why; no
placeholder numbers are ever printed.

Always applied: photos are re-encoded from pixels, so no original metadata (GPS, thumbnails) is carried along; file
paths on your Mac are shortened to file names; the export lists its privacy settings.

> **Known issue:** with "Include photos and landmark positions" **off**, PDF and HTML contain no face imagery, but
> a **JSON** export made by the engine still contains the **landmark coordinates**. The app does not yet pass the
> engine's separate `include_landmarks` setting. If that matters to you, do not share JSON exports until this is
> fixed. **TODO(final UI)** — see [PRIVACY.md](PRIVACY.md#6-exports).

A copy of each export also stays inside the analysis folder (`exports/`) until you delete the analysis.

---

## 12. Encyclopedia

Offline, evidence-graded articles: grooming, hair, facial hair, brows, glasses, skin, makeup, expression, posture,
clothing and colour, photography, attractiveness research, how the analysis works, community vocabulary and its
history, privacy, and educational medical topics. Every article shows evidence-class badges and lists its sources.
Search uses a precomputed index.

The app reads the prebuilt knowledge base (`knowledge/index.json`, `search_index.json`, `sources.json`, built by
`scripts/build_knowledge.py`). It contains 167 articles in 22 categories, including one generated article for each
of the 108 measurements ("Measurements explained") and 27 evidence-by-topic articles. The app looks for it in the
app bundle, then in the installed engine folder. If neither is found, it falls back to listing the raw Markdown
files bundled from `research/` and `docs/`.

These user documents (`docs/*.md`) are not part of the prebuilt knowledge base. The app bundle holds a copy in
`Aesthetica.app/Contents/Resources/Knowledge/docs/`, and the project folder has the originals. **TODO(final UI)**:
re-check once the Encyclopedia screen is final.

---

## 13. Settings

| Section | Setting | Effect |
|---|---|---|
| Analysis engine | Status, Check, Restart, Version, Methodology, Models, Registries, Location | Health of the local engine |
| | Python interpreter (optional override), Choose… | Use another venv that has the engine installed |
| | Install / Repair Engine… | Runs the bundled installer (the only step that uses the network); log shown below |
| | Show Engine Folder; Recent engine log | For troubleshooting. The log is kept in memory only and contains no image data or landmark coordinates |
| Analysis defaults | Performance | Fast / Balanced / Thorough (section 2.4) |
| | Reference norms | Default for new analyses; still chosen per analysis, never inferred |
| | Budget, Maintenance | Defaults for recommendation ranking |
| | Frameworks | Framework ids passed to the engine. The engine currently always reports only its own tier convention, so this field has no effect |
| | Show community frameworks (evidence class 4) | Hides frameworks marked as community conventions |
| | Stop waiting after N min without progress | Inactivity timeout for an analysis (default 10 min) |
| Capture | Auto-capture; Offer a head-turn video; Show sensor values; Camera field of view | See section 4 |
| Storage | Library location (Change…, Use Default, Show in Finder) | Where analyses are stored. Existing analyses are **not** moved |
| | Analyses; Space used; Rebuild Library Index | Housekeeping |
| Privacy | Include photos and landmark positions in exports by default; Include camera metadata (EXIF) in exports by default | Export defaults (both off) |
| | Delete All Data… | Removes every analysis, copied photo, correction, export and capture. Keeps settings and the engine |

---

## 14. Reference: labels used in the app

**Evidence classes** (used for every interpretation, observation and recommendation):

| Badge | Meaning |
|---|---|
| E1 | Directly measurable characteristic (a fact about the photo's geometry or optics) |
| E2 | Statistically supported association with rated attractiveness |
| E3 | Subjective or variable preference |
| E4 | Community-specific or professional convention (untested) |
| E5 | Speculative, unsupported or contradicted (used for warnings and myth checks) |

**Measurement reliability:** high · moderate · low · unavailable. **Region reliability:** high (≥ 0.80) ·
moderate (≥ 0.60) · low (≥ 0.30) · unusable. **Issue detection:** Measured · Reliable detection · Indicator only.
**Issue severity:** info · minor · moderate · major · critical. **Photo quality:** good · usable with limitations ·
limited · insufficient. **View:** frontal (≤ 10° off-axis) · near-frontal (≤ 20°) · oblique (≤ 60°) · profile
(> 60°, or detected as a side view).

---

## 15. A note on well-being

Looking closely at your own face can be unsettling. A few things to remember:

* Most of what changes a face in a photo is the photo. Distance, light and angle can move a measurement by more
  than the real differences between people. Before concluding anything about your face, compare good photos.
* The estimate describes how one small, young, online panel rated studio photos. People's tastes differ widely;
  a single person agrees with that panel only partly. Nothing here measures your worth, your attractiveness to the
  people who matter to you, or your health.
* Distinctive features are not defects, and the average face is not the "best" face. "Weaker points" are
  statistical descriptions, not flaws. Many relate to photography or grooming.
* The app has no streaks, notifications or leaderboards on purpose. You don't need to re-analyse often. Changes
  between analyses are usually photographic.
* Some practices promoted in online "looksmaxxing" communities are harmful (the Encyclopedia has an article on
  them). Aesthetica never recommends procedures. Anything medical, dental or surgical belongs with a qualified
  professional.
* If thoughts about your appearance take up a lot of your time, cause distress, or make you avoid people or
  places, consider talking to a doctor or a mental-health professional. That is a common and treatable
  experience, and it is a good reason to step away from tools like this one.
