# Competitor Feature Matrix — Aesthetica (Team 4, Competitive Intelligence)

Access date for every source: **2026-12-02**. Source IDs (`[S#]`) resolve in `research/competitors/sources.json`.
Prices are as observed on that date, mostly from user reviews, because App Store web pages no longer show in-app purchase price lists.

## Legend

| Symbol | Meaning |
|---|---|
| ✓ | Publicly documented by the vendor (listing, website, policy, brochure) or shown in the vendor's own store screenshots |
| partial | Partly present, present only as instructions or disclaimers, or present with documented caveats (see cell note) |
| ✗ | Publicly documented as absent (for example, "Milly doesn't evaluate overall facial beauty") |
| ✗* | Not present in **any** public material reviewed (listing, screenshots, website). Likely absent, but not proven |
| unknown | No public information either way |
| n/a | Not applicable to this product type |

How the columns are defined:
- **Landmarks shown**: the user sees landmark points or measurement lines drawn on their own image.
- **Confidence/uncertainty shown**: per-score or per-measurement uncertainty, a quality grade, or the product withholding unreliable values. A plain disclaimer counts as no more than "partial".
- **Pose handling**: the product detects or corrects head yaw, pitch or roll, or controls them physically. Text instructions alone count as "partial".
- **Perspective handling**: correction or detection of camera-distance and lens (focal length) distortion, or metric 3D capture that avoids it.
- **Lighting handling**: standardized lighting, a lighting check, or correction. Text tips alone count as "partial".
- **Local processing**: ✓ means the vendor states that face analysis runs entirely on the device. "partial" means some steps are local and some are in the cloud. ✗ means photos are uploaded, per the vendor's own policy, listing or privacy label.

---

## Table A — Analysis outputs

| # | Product (segment) | Landmarks shown | # measurements | Profile analysis | Symmetry | Skin analysis | Score | Tier | Confidence/uncertainty shown | Sources |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **QOVES** (human-curated report) | partial (sample report shows thirds and feature graphics) | "160+" assessments (FAQ also says "100+"); "521" or "512" landmarks, both figures appear | ✓ (side and quarter profiles; chin projection) | ✓ | ✓ (skin quality, wrinkle depth in µm) | ✓ ("Qoves® scores"/biometrics; percentiles) | unknown | ✗* (percentiles shown, no intervals) | [S1][S2] |
| 2 | **Umax** (looksmaxxing) | ✗* | 6 sub-scores (Overall, Potential, Masculinity, Skin Quality, Jawline, Cheekbones; 0–100) | unknown | unknown | partial ("Skin Quality" score) | ✓ (0–100, potential, "better than 81% of people" bell curve) | ✗* | ✗* | [S5][S76] |
| 3 | **LooksMax AI** (Mnkybrain) | unknown | unknown | unknown | unknown | unknown | ✓ | unknown | ✗* | [S6] |
| 4 | **LooxUP** | unknown | unknown | unknown | unknown | partial ("skin tone") | ✓ (decimal /10, e.g. 6.7–8.4 per review) | unknown | ✗* | [S7] |
| 5 | **UCHAD** | ✗* | feature breakdown (jawline, eye area, hair, skin quality, "aura") | unknown | ✓ (listed) | ✓ (premium) | ✓ (0–100 + potential) | ✓ (Chadlite / Chad / Gigachad labels) | ✗* | [S8][S76] |
| 6 | **PSL** (IQ Labs) | ✓ ("landmark tracing") | "30+" | ✓ (front + side photo) | unknown ("Harmony" pillar) | ✓ | ✓ (PSL 1–8 + potential) | ✓ (e.g. "5 · HTN", "7 · Chad") | ✗* | [S9][S76] |
| 7 | **Ascension** | ✓ ("drawn right onto your face"; 528 points) | 28 metrics in 5 regions | ✓ | ✓ | partial (skin axis on balance radar; not among the 28 metrics) | ✓ (/10, potential, percentile) | ✓ ("your tier") | partial ("scan quality" and "landmarks detected" indicators; reference-range bars; no intervals) | [S10][S11][S76] |
| 8 | **Symme** | ✓ (3D mesh with measurement lines) | 76 (also stated as "60+" measurements / "100+" traits) | ✓ (3D, both profiles) | ✓ (in mm) | ✓ (skin score) | ✓ (/10, potential, percentile) | ✓ ("htn", "chadlite" labels) | partial (measurements it can't read reliably are "held back rather than guessed"; no intervals) | [S14][S15][S76] |
| 9 | **FaceKit** | unknown | unknown | unknown | ✓ | unknown | ✓ (/100 per review) | unknown | ✗* | [S16] |
| 10 | **Areum** | ✗* | n/a (holistic model) | unknown | unknown | unknown | ✓ (/10, Elo, percentile, by-demographic breakdown) | ✗* | ✗* | [S20][S76] |
| 11 | **"Aesthetica: AI Face Analysis"** (third-party app with the same name) | unknown | 8 area scores | unknown | ✓ (one of 8 areas) | ✓ (one of 8 areas) | ✓ (1–10 + potential) | unknown | ✗* | [S67] |
| 12 | **FaceRate** | unknown | 6 feature ratings /10 | ✓ (side photo required) | unknown | ✓ | ✓ | unknown | ✗ (disclaimer: results "may change with lighting, angle, expression, and camera setup") | [S21] |
| 13 | **Facemetrics AI** | partial ("468 points" landmark detection) | unknown | unknown | ✓ | unknown | ✓ ("similar to PSL scores") | unknown | ✗* | [S28] |
| 14 | **Moggr** | unknown | per-feature symmetry %, thirds, mid-face ratio | unknown | ✓ (% per feature) | ✓ (skin quality) | partial | unknown | ✗* | [S13] |
| 15 | **JawMax** | unknown | jaw-focused scores | unknown | ✓ | unknown | ✓ ("Aesthetic Score System") | unknown | ✗* | [S12] |
| 16 | **LooksLab** | unknown | unknown | unknown | unknown | unknown | ✓ | unknown | ✗* | [S69] |
| 17 | **Caarisma** | unknown | "over 200 facial landmarks" | unknown | unknown | ✓ (texture, wrinkles, volume) | ✓ ("Facial Aesthetic Index" per review) | unknown | ✗* | [S68] |
| 18 | **Milly – Measure Face Offline** (geometry) | ✓ ("instant replay" of each measurement) | "45+" plus a custom measurement editor | ✗ (single front selfie; a reviewer asks for side profiles) | ✓ | ✗ | ✗ (explicitly doesn't rate beauty) | ✗ | ✗* | [S17] |
| 19 | **Miroir – Golden Ratio Face** | ✓ (replay) | unknown count | ✗ (single front photo) | unknown | ✗ | ✗ ("cannot evaluate your overall facial beauty") | ✗ | ✗* | [S25] |
| 20 | **MeshScore** | unknown | 15 (symmetry, thirds, canthal tilt, jaw angularity, FWHR …) | ✗ (front photo) | ✓ | ✗ | ✓ (vs reference profiles by age, ethnicity and "look") | unknown | partial (caveat that results vary with lighting, angle and expression) | [S19] |
| 21 | **Symmi Face** | unknown | unknown | unknown | ✓ | unknown | ✓ (symmetry scores) | unknown | ✗* | [S18] |
| 22 | **FaceTag** | partial (small thumbnails with dots, per review) | ~13 ratios (face, eyes, nose, mouth) vs "average face" | ✗* | unknown | ✗ | ✓ (beauty score, e.g. 77–92) | ✗ (face "type" labels only) | ✗* | [S23] |
| 23 | **BeautyScan** | partial (golden-ratio mask overlay) | unknown | ✗* | ✓ | ✗* | ✓ | ✗* | ✗* | [S22] |
| 24 | **FaceScore / Golden Ratio Face Analyzer AI** | unknown | size, symmetry, shape, balance, apparent age | ✗* | ✓ | ✗ (personal color only) | ✓ (golden-ratio closeness) | ✗* | ✗* | [S24] |
| 25 | **Face Symmetry: nobody's perfect** | ✗ | 0 (mirror composites) | ✗ | partial (visual only) | ✗ | ✗ | ✗ | ✗ | [S26] |
| 26 | **PrettyScale** (web) | ✓ (user places key-points) | unknown (hand-crafted rules) | ✗* | ✓ | ✗* | ✓ (1–100) | ✗ | ✗ ("could be incorrect") | [S48][S49] |
| 27 | **Perfect Corp PSL Calculator / Facial Harmony Test** (web demos) | unknown | ~10 ratios + ~18 attributes | ✗ (front photo) | partial | ✗ | ✓ (harmony score; no numeric PSL) | ✗ | ✗* | [S37][S38] |
| 28 | **Photofeeler** (human raters) | ✗ | n/a | n/a | n/a | n/a | ✓ (1–10 per trait: smart, trustworthy, attractive, …) | ✗ | ✓ (confidence intervals; low-vote tests labeled "Rough") | [S50][S51] |
| 29 | **FACESTAT** (historical crowd rating) | ✗ | n/a | n/a | n/a | n/a | ✓ (crowd ratings) | ✗ | unknown | [S53] |
| 30 | **Perfect Corp AI Skin Diagnostic** (skin, B2B) | n/a | "15+" skin concerns + skin type + skin age | partial (front, left, right captures) | n/a | ✓ | ✓ (per-concern scores, skin age) | ✗ | ✗* (claims only) | [S36] |
| 31 | **FaceApp** (simulation) | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | [S29] |
| 32 | **YouCam Makeup** (simulation) | n/a | n/a | n/a | n/a | partial ("skin score" per user review) | partial | n/a | ✗* | [S30] |
| 33 | **Hairstyle Try On** (KBMSoft) | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | [S31] |
| 34 | **Glowify** | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | [S34] |
| 35 | **Warby Parker** (glasses try-on) | ✗ | PD, face width (functional) | n/a | n/a | n/a | n/a | n/a | n/a | [S32][S72] |
| 36 | **Zenni** (glasses try-on) | ✗ | PD tool | n/a | n/a | n/a | n/a | n/a | n/a | [S33][S70] |
| 37 | **Canfield VECTRA H2** (clinical 3D) | partial (automated 3D measurements; on-image landmark display not documented) | unknown (automated measurements, volume) | ✓ (3D) | ✓ (3D) | ✓ (spots, wrinkles, texture, pores, red/brown) | partial (skin feature scores) | ✗ | unknown | [S40] |
| 38 | **Canfield VISIA** (clinical skin) | n/a | 8 skin features + 3D contour | unknown | unknown | ✓ | ✓ (feature scores, "TruSkin Age") | ✗ | unknown | [S41] |
| 39 | **Crisalix** (surgical simulation) | unknown | unknown | ✓ (3D) | unknown | ✗* | ✗ | ✗ | ✗ ("illustrative purposes only") | [S42] |
| 40 | **Dolphin Imaging** (ortho/ceph) | ✓ (digitized ceph landmarks, tracings over the lateral photo) | ">400" lateral analyses + frontal analyses | ✓ | partial (frontal ceph analyses, e.g. Grummons; AP symmetry for study models) | ✗ | ✗ | ✗ | unknown | [S43] |
| 41 | **3Shape OrthoAnalyzer** | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | — (no public feature documentation found) |
| 42 | **OpenFace** (research toolkit) | ✓ | landmarks, head pose, action units, gaze | n/a | n/a | ✗ | ✗ | ✗ | unknown | [S44][S45] |
| 43 | **Face++ Beauty Score** (cloud API) | ✓ (Face Landmarks API) | n/a | ✗* | ✗* | ✗* | ✓ (beauty "from both male's and female's perspective") | ✗ | ✗* | [S46] |
| 44 | **Betaface** | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | [S47] (site unreachable) |

---

## Table B — Capture and robustness (pose, perspective, lighting, inputs)

| # | Product | Pose handling | Perspective / lens handling | Lighting handling | Multi-photo | Video | 3D | Sources |
|---|---|---|---|---|---|---|---|---|
| 1 | QOVES | partial (6 prescribed angles, human review) | unknown | unknown ("clear photos") | ✓ (6; policy says up to 8 angles) | ✗* | ✗* | [S1][S2] |
| 2 | Umax | unknown | ✗* | unknown | ✗* ("group scanning" = several faces in one photo) | ✗* | ✗* | [S5] |
| 3 | LooksMax AI | unknown | ✗* | unknown | partial ("Upload your photos") | ✗* | ✗* | [S6] |
| 4 | LooxUP | ✗* (review: score varied 6.7–8.4 at the same pose; distance and flash changed results) | ✗* | ✗* | unknown | ✗* | ✗* | [S7] |
| 5 | UCHAD | unknown | ✗* | unknown | ✗* | ✗* | ✗* | [S8] |
| 6 | PSL | unknown | ✗* | unknown | ✓ (front + side) | ✗* | ✗* | [S9] |
| 7 | Ascension | partial (scan-quality indicator; a review says the app reuses the earlier photo even when asked for a new one) | ✗* | unknown | ✓ (front + side) | ✗* | ✓ (TrueDepth 3D scan for progress) | [S10][S76] |
| 8 | Symme | partial→✓ (guided scan; measurements unreadable because of "a turned head" are withheld) | partial (claims depth data avoids "lens distortion"; unverified) | partial ("Light, pose and expression still matter … follow the in-app scan guide") | ✓ (front + both profiles) | unknown | ✓ (TrueDepth; "1,220-point mesh" on the website vs "1,300 depth points" on the listing) | [S14][S15] |
| 9 | FaceKit | unknown | unknown | unknown | unknown | ✗* | ✓ | [S16] |
| 10 | Areum | unknown | unknown | unknown | unknown | ✗* | ✓ ("rates your 3D scan") | [S20] |
| 11 | "Aesthetica: AI Face Analysis" | unknown | ✗* | unknown | ✗ (single selfie) | ✗* | ✗* | [S67] |
| 12 | FaceRate | ✗ (disclaimer only) | ✗ (disclaimer mentions "camera setup") | ✗ (disclaimer; outputs lighting *tips*) | ✓ (front + side) | ✗* | ✗* | [S21] |
| 13 | Facemetrics AI | unknown | ✗* | unknown | unknown | ✗* | ✗* | [S28] |
| 14 | Moggr | unknown | ✗* | unknown | partial ("selfies") | ✗* | ✗* | [S13] |
| 15 | JawMax | unknown | ✗* | unknown | unknown | ✗* | ✗* | [S12] |
| 16 | LooksLab | unknown | ✗* | unknown | unknown | ✗* | ✗* | [S69] |
| 17 | Caarisma | unknown | unknown | unknown | unknown ("30-second scan") | unknown | unknown | [S68] |
| 18 | Milly | unknown | ✗* | ✗* | ✗ (single selfie) | ✗* | ✗* | [S17] |
| 19 | Miroir | partial ("Auto-rotates and aligns your face", i.e. in-plane alignment) | ✗* | ✗* | ✗ | ✗* | ✗* | [S25] |
| 20 | MeshScore | partial (guided selfie; disclaimer) | ✗* | partial (disclaimer) | ✗ | ✗* | ✗* | [S19] |
| 21 | Symmi Face | unknown | unknown | partial (helps with "Improving photo angles and lighting", per listing) | unknown | ✗* | partial (name says "3D"; method not documented) | [S18] |
| 22 | FaceTag | ✗* (same selfie gave 86 and 77) | ✗* | ✗* | ✗ | ✗* | ✗* | [S23] |
| 23 | BeautyScan | ✗* | ✗* | ✗* | ✗* | ✗* | ✗* | [S22] |
| 24 | FaceScore | partial (user aligns on-screen guide lines) | ✗* | ✗* (notes expression and makeup change results) | ✗* | ✗* | ✗* | [S24] |
| 25 | Face Symmetry: nobody's perfect | ✗ (user must align; developer advises having a friend take the photo) | ✗ | ✗ (advises a neutral background) | ✗ | ✗ | ✗ | [S26] |
| 26 | PrettyScale | ✗* (manual key-points) | ✗* | ✗* | ✗* | partial (webcam input) | ✗ | [S48] |
| 27 | Perfect Corp web tools | partial (instructions: "face the camera at eye level", "Avoid … angled shots") | ✗* | partial (instructions: "soft, even light") | ✗ | partial (live camera) | ✗* | [S37][S38] |
| 28 | Photofeeler | n/a (rates the photo as presented; "Scores change with every photo") | n/a | n/a | ✓ (multiple tests) | ✗ | ✗ | [S50] |
| 29 | FACESTAT | n/a | n/a | n/a | unknown | ✗ | ✗ | [S53] |
| 30 | Perfect Corp AI Skin Diagnostic | unknown | ✗* | partial (claims it works "even in varying conditions"; no published check) | ✓ (front, left, right for "180° Full Face Mapping") | ✓ (live camera mode) | ✗* | [S36] |
| 31 | FaceApp | unknown | n/a | n/a | ✗ | unknown | ✗* | [S29] |
| 32 | YouCam Makeup | ✓ (live AR tracking) | n/a | unknown | ✗ | ✓ (live camera, "Video Retouch") | ✗* | [S30] |
| 33 | Hairstyle Try On | partial (user drags and fits the hair manually) | n/a | ✗ | ✗ | ✗ | ✗ | [S31] |
| 34 | Glowify | ✗* (review: image must fit "spatial parameters") | n/a | ✗* | ✗* | ✗* | ✗* | [S34] |
| 35 | Warby Parker | ✓ (real-time ARKit tracking) | ✓ (TrueDepth metric scale) | unknown | n/a | ✓ (live) | ✓ | [S32][S72] |
| 36 | Zenni | ✓ (real-time) | partial (PD entry or tool "to improve the scale accuracy") | unknown | n/a | ✓ (live) | ✓ ("3D Virtual Try-On") | [S33][S70] |
| 37 | Canfield VECTRA H2 | ✓ (clinical capture protocol) | ✓ (stereophotogrammetry, 1.2 mm resolution) | ✓ (on-board flash, "clinical lighting") | ✓ (multi-view stereo; optional turntable) | ✗* | ✓ | [S40] |
| 38 | Canfield VISIA | ✓ (headrest, chinrest, motorized height) | partial (fixed booth geometry) | ✓ (standard, cross-polarized and UV lighting; auto white balance) | ✓ | ✓ (video capture mode) | ✓ (VISIA 3D) | [S41] |
| 39 | Crisalix | unknown | unknown | unknown | ✓ (3 photos) | ✗* | ✓ | [S42] |
| 40 | Dolphin Imaging | partial (photo alignment: "Dolphin will align photos in one single screen") | ✓ ("life size with simple calibration"; x-ray calibration) | ✗* | ✓ | ✗* | ✓ (brochure: "2D/3D images") | [S43] |
| 41 | 3Shape OrthoAnalyzer | unknown | unknown | unknown | unknown | unknown | unknown | — |
| 42 | OpenFace | ✓ (head-pose estimation) | ✗ | ✗ | n/a | ✓ (tracking) | unknown | [S44] |
| 43 | Face++ Beauty | ✓ (head-pose attribute) | ✗* | partial (claims "Adapt to Various Lighting Scenes") | ✗ | ✗ | ✗ | [S46] |
| 44 | Betaface | unknown | unknown | unknown | unknown | unknown | unknown | [S47] |

---

## Table C — Outputs, privacy, business model

| # | Product | Recommendations | Simulation types | Report export (PDF) | Local processing | Price model (as observed 2026-12-02) | Sources |
|---|---|---|---|---|---|---|---|
| 1 | QOVES | ✓ (non-surgical protocol, "450+" methods, letter from the team) | ✓ (before/after "best-looking self" visualizations; hairstyle) | partial (report downloadable from the dashboard; format not stated) | ✗ (uploaded; EU/US hosting; 2-year retention) | Annual membership. Price is rendered client-side and wasn't captured; reviewers cite ~$150 / £150 | [S1][S2][S4] |
| 2 | Umax | ✓ (glow-up routine, streaks) | ✓ ("You as a 10/10" generated image) | ✗* (Save/Share image card) | ✗ (servers in the US; face scans kept up to 1 year) | Subscription required for results, plus extra paid scans and one-time purchases (reviews: "$5 PER SCAN", ratings "$3 each") | [S5][S57][S60] |
| 3 | LooksMax AI | ✓ | unknown | unknown | ✗ (label: photos collected) | Subscription (reviews: ~$4/month) | [S6] |
| 4 | LooxUP | ✓ (skin care, hairstyle, clothing; "ranking of men in your area") | unknown | unknown | unknown | Weekly plan with 3-day trial, or monthly (review: "costs 10/week") | [S7] |
| 5 | UCHAD | ✓ | ✓ ("AI Portrait Generation", "See yourself as a 10") | ✗* (share card) | ✗ (label: photos collected) | Free basic score; premium subscription/IAP (Google Play review: "approximately $11.50" to see result) | [S8][S62] |
| 6 | PSL | ✓ (daily routine; AI coach) | ✓ ("future you, a new haircut or beard, a leaner build"; 1/5/8-PSL renders) | unknown | ✗ (Google Firebase storage; OpenAI receives photos; kept up to 3 years after last use) | Subscription, with separate purchases for extra scans and AI previews | [S9][S59] |
| 7 | Ascension | ✓ ("Ascension Stack", AI coach, daily exercises) | ✓ (Morph/"see your potential", haircuts, "dating images") | ✗* (share card) | partial (landmarking and side photo on device; **front photo sent to Google Cloud**, which contradicts the store badge "100% PRIVATE · ONLY ON YOUR DEVICE") | Subscription (review: ~$20/year exit offer; £10 on Android) | [S10][S11][S58][S61][S76] |
| 8 | Symme | ✓ (protocol, skincare actives, exercises, nutrition; "every recommendation explains the why") | ✓ (optional "full potential" image via fal.ai; hairstyle studio) | unknown | partial (3D scan on device; photos and points sent to host, photos deleted after analysis; no training) | Weekly or yearly subscription (prices not listed) | [S14][S15] |
| 9 | FaceKit | unknown | unknown | unknown | ✗ (label: photos and "Body / Head" linked to identity) | Subscription | [S16] |
| 10 | Areum | ✗* | ✗* | unknown | partial ("3D scan stays on your device"; label lists photos and sensitive info collected) | Per-report payment (reviews: $34–35) plus weekly plan | [S20] |
| 11 | "Aesthetica: AI Face Analysis" | ✓ (morning and night routine) | unknown | ✗* (story card) | ✗ (photo sent for cloud AI; history kept on device; label "Data Not Collected") | First scan free (overall score); premium subscription | [S67] |
| 12 | FaceRate | ✓ (skincare, grooming, makeup, style, posing, lighting) | ✗* | unknown | ✗ (photos sent for AI analysis, "not retained") | **One-time lifetime purchase** | [S21] |
| 13 | Facemetrics AI | ✓ | ✗* | unknown | unknown | Subscription; some free scans (review) | [S28] |
| 14 | Moggr | ✓ | ✓ (50 hairstyles, "8 advanced AI models") | unknown | ✗ (label: user content may be used to track) | unknown | [S13] |
| 15 | JawMax | ✓ (exercises, nutrition) | partial ("AI-assisted views" of progress) | unknown | unknown (label: "Data Not Collected") | IAP (review: "30 bucks") | [S12] |
| 16 | LooksLab | ✓ (mewing, massage, routines) | ✗* | unknown | ✗ (label: photos linked to identity) | Weekly subscription with $1 trial (reviews: "$20 a week"; extra $17 unlock) | [S69] |
| 17 | Caarisma | ✓ (treatments; expert network) | ✗* | unknown | ✗ (label: photos and precise location linked) | unknown | [S68] |
| 18 | Milly | ✗ | ✗ | unknown | ✓ ("performs every measurement completely offline"; "Data Not Collected") | Monthly, annual or **lifetime** | [S17] |
| 19 | Miroir | ✗ | ✗ | unknown | ✓ (on-device; "Data Not Collected") | Monthly, annual or lifetime (changed from ad-supported) | [S25] |
| 20 | MeshScore | ✗* | ✗ | unknown | ✓ ("never uploaded") | IAP (review: "$6 just to get a scan") | [S19] |
| 21 | Symmi Face | ✓ | ✗* | unknown | ✓ (claim: "all analysis happens on your device") | IAP (label lists purchases) | [S18] |
| 22 | FaceTag | ✗* (review wishes it said what to fix) | ✗ | ✗* | ✗ (label: photos linked to identity) | Monthly premium + ads | [S23] |
| 23 | BeautyScan | ✓ ("beauty tips"; "face reading") | ✗* | ✗* | unknown | Free + ads + IAP | [S22] |
| 24 | FaceScore | ✓ (tips, AI chat, hairstyle and makeup suggestions) | ✗* | ✗* | unknown | Free + upgrades | [S24] |
| 25 | Face Symmetry: nobody's perfect | ✗ | partial (mirrored "perfectly symmetrical" composites) | ✗ | unknown | Ads, or a paid ad-free version | [S26] |
| 26 | PrettyScale | ✗ | ✗ | ✗ | unknown (claims photos "not saved or shared") | Free | [S48] |
| 27 | Perfect Corp web tools | ✓ (recommended looks, makeup tips) | ✗* | partial ("ready to save or share") | unknown (says it runs "right in the browser"; storage not stated) | Free demo (B2B upsell) | [S37][S38] |
| 28 | Photofeeler | partial (voter notes) | n/a | ✗* | ✗ (human voters view the photo) | Free by voting, or paid credits | [S50][S51] |
| 29 | FACESTAT | ✗ | n/a | ✗ | ✗ (public crowd rating) | Free (historical) | [S53] |
| 30 | Perfect Corp AI Skin Diagnostic | ✓ (product recommendations) | ✗* | unknown | ✗ (cloud API/SDK) | B2B licensing | [S36] |
| 31 | FaceApp | ✗ | ✓ (beard/mustache, hairstyle and color, hair volume, makeup, feature enlarge/shrink, wrinkle smoothing; before/after compare) | n/a | ✗ (GCP/AWS; deleted "within 24 to 48 hours" after last edit) | Freemium subscription | [S29][S39] |
| 32 | YouCam Makeup | ✓ (AI beauty agent, product recs) | ✓ (live makeup, hair color, face shaper, "AI Facelift", outfits, nails, video retouch) | n/a | ✗ (label: photos linked; tracking incl. location) | Freemium subscription | [S30][S65] |
| 33 | Hairstyle Try On | partial (face-shape tips) | ✓ (template hair overlays, 33 free / 750+ paid, 50+ colors) | n/a | ✓ ("Data Not Collected"; review praises it) | IAP style packs (review: all packs ~$5) | [S31] |
| 34 | Glowify | partial (face-shape and seasonal color suggestions) | ✓ (generative hairstyle, color, makeup, glasses, mustache, outfits) | n/a | ✗* (tracking incl. location; photo handling not stated) | Subscription with trial | [S34] |
| 35 | Warby Parker | ✓ (AI frame "Advisor") | ✓ (AR glasses) | n/a | partial ("We do not save or store any face scan data") | Free tool (frames from $95) | [S32][S72] |
| 36 | Zenni | ✓ (AI image search) | ✓ (3D glasses try-on) | n/a | partial→✓ (try-on media "stored locally in your browser's cache"; earlier BIPA suit against its vendor Ditto) | Free tool (frames from $6.95) | [S33][S70][S71] |
| 37 | Canfield VECTRA H2 | partial (consultation tool) | ✓ (Face Sculptor: rhinoplasty, chin augmentation/liposuction, injectables, face lift, lips, resurfacing) | partial (ViewMyConsult patient portal) | unknown (clinic system) | Quote-based capital equipment | [S40] |
| 38 | Canfield VISIA | ✓ ("200+" product/treatment library) | partial ("simulation of likely outcomes") | ✓ (personalized printed reports) | unknown | Quote-based | [S41] |
| 39 | Crisalix | ✗* | ✓ (3D face, breast and body procedures) | unknown | ✗ (photos uploaded to account) | "one-off payment from only 44 USD" (patient); surgeon plans | [S42] |
| 40 | Dolphin Imaging | partial (treatment planning) | ✓ (treatment simulation, soft-tissue profile, growth, "Movie Morphing") | unknown | unknown (practice software) | Licensed software (quote) | [S43] |
| 41 | 3Shape OrthoAnalyzer | unknown | unknown | unknown | unknown | unknown | — |
| 42 | OpenFace | n/a | n/a | n/a | ✓ (local toolkit) | Free **only** for noncommercial research; commercial licence via CMU | [S44][S45] |
| 43 | Face++ Beauty | n/a | n/a | n/a | ✗ (cloud API) | Free tier + pay-as-you-go | [S46] |
| 44 | Betaface | unknown | unknown | unknown | unknown | unknown | [S47] |

---

## Coverage summary (Tables A–C, 44 rows)

| Capability | Products with ✓ | Notes |
|---|---|---|
| Uncertainty shown to user | **1** (Photofeeler, confidence intervals + "Rough" label) | Partial: Symme (withholds unreliable measurements), Ascension (scan-quality indicator), MeshScore (disclaimer). **No measurement app shows per-measurement error.** |
| Pose handling beyond instructions | Consumer measurement apps: **0** fully; partial: Symme, Miroir, Ascension, QOVES (human), FaceScore | Fully handled only by clinical hardware (VISIA, VECTRA) and AR try-on (Warby Parker, Zenni, YouCam) |
| Perspective / lens-distortion handling | **0** consumer 2D apps | Only metric 3D (VECTRA, Warby Parker TrueDepth) and calibration (Dolphin). Symme *claims* it via depth. |
| Lighting handling beyond instructions | **0** consumer apps | Standardized lighting only in VISIA and VECTRA |
| Local-only processing (vendor-stated) | 6 consumer: Milly, Miroir, MeshScore, Symmi, Hairstyle Try On, OpenFace (toolkit) | None of the high-volume looksmaxxing apps is local-only. Ascension *advertises* on-device but uploads the front photo. |
| Video input for analysis | **0** analysis apps | Video and live input exist only for AR try-on/makeup and clinical capture |
| PDF report export | **1** clearly (VISIA printed reports); partial: QOVES | Consumer apps use social "share cards" instead |
| Tier labels | 4 apps (UCHAD, PSL, Symme, Ascension) | UCHAD, PSL and Symme show forum-derived labels ("HTN", "Chadlite", "Chad", "Gigachad") in their own store screenshots. Ascension advertises "your tier", but the labels it uses are not shown publicly. |
