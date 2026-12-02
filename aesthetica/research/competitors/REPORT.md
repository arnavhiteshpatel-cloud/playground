# Competitive Analysis: Facial-Aesthetics Analysis, Looksmaxxing, Simulation and Clinical Imaging Products

**Prepared by:** Team 4 (Competitive Intelligence), Aesthetica project
**Access date for all sources:** 2026-12-02. Prices, rating counts and policies change; everything here is as observed on that date.
**Companion files:** `feature_matrix.md` (capability matrix with footnotes) and `sources.json` (sources `S1`–`S77`, cited inline as `[S#]`).

---

## 0. Executive summary

1. **The market splits in two.** On one side are mass-market AI rating apps (Umax, LooksMax AI, LooxUP, UCHAD, PSL, Ascension, and dozens of clones), with tens of thousands of App Store ratings and up to 10M+ Android installs [S5][S6][S7][S60]. On the other are low-volume tools that put *measurement* first: Milly, Miroir, MeshScore and Symme. Above both sits one premium human-reviewed report service (QOVES), and clinical imaging (Canfield VECTRA/VISIA, Crisalix, Dolphin) operates as a separate professional tier.
2. **No consumer product shows calibrated uncertainty for facial measurements.** The only product in the whole set that shows confidence intervals is Photofeeler, which is a *human-voting* service [S51]. The best consumer pattern found is Symme, which withholds measurements it "can't read reliably … rather than guessed" [S15].
3. **Pose, perspective (lens and camera distance) and lighting are essentially unhandled in consumer 2D apps.** Users and vendors report score swings from pose, distance, flash, mirroring and simply re-running the same photo [S5][S7][S10][S21][S23]. Only clinical rigs (VISIA headrest, multi-mode lighting; VECTRA stereophotogrammetry) and AR try-on (TrueDepth) control these factors [S40][S41][S32][S72].
4. **Face photos are mostly processed in the cloud, and privacy claims are sometimes contradictory.** Ascension's store page promises "your photos never leave your phone", yet its privacy policy says front photos are "transmitted … to Google Cloud Platform (GCP) Cloud Functions" [S10][S58]. PSL sends face photos to OpenAI and keeps them up to 3 years after last use [S59]. Only a handful of small apps (Milly, Miroir, MeshScore, Symmi) state fully on-device analysis [S17][S25][S19][S18].
5. **Monetization dark patterns dominate reviews.** Common complaints: scanning first and paywalling results second, forced App Store rating prompts, weekly subscriptions, $1 trials converting to high weekly prices, per-scan charges on top of subscriptions, and charges after cancellation [S5][S8][S9][S19][S20][S27][S62][S69].
6. **Accuracy claims are unvalidated.** Examples: "The only accurate facial analysis" (Ascension screenshots), "The only accurate attractiveness rating" (Areum), "clinical-grade metrics", and Perfect Corp's "95% clinical accuracy", which the same page also describes as "95% test-retest reliability" [S10][S20][S36][S76]. The one published head-to-head comparison found was written by a vendor (Photofeeler-D3). It reports PrettyScale at only 53% correlation with human ratings on the London Faces set [S49].
7. **Simulation is either crude template overlays (privacy-friendly, no identity loss) or generative "you as a 10/10" images (identity drift, frequent failures, upsell).** QOVES itself warns that LLM image edits cause "identity loss" [S1]. Trustpilot reviewers still call QOVES's own previews "completely unrealistic" [S4].
8. **Name conflict:** a third-party App Store app called **"Aesthetica: AI Face Analysis"** (released 2025-06-27, 847 US ratings) already exists in this exact category [S67]. Product and legal teams should review the name before launch.

---

## 1. Scope, method and limitations

**Products investigated (44 rows in the matrix):** QOVES; Umax; LooksMax AI; LooxUP; UCHAD; PSL (IQ Labs); Ascension; Symme; FaceKit; Areum; "Aesthetica: AI Face Analysis"; FaceRate; Facemetrics AI; Moggr; JawMax; LooksLab; Caarisma; Milly; Miroir; MeshScore; Symmi Face; FaceTag; BeautyScan; FaceScore (Golden Ratio Face Analyzer AI); Face Symmetry: nobody's perfect; PrettyScale; Perfect Corp's web PSL and Facial Harmony tools; Photofeeler; FACESTAT; Perfect Corp AI Skin Diagnostic / YouCam; FaceApp; YouCam Makeup; Hairstyle Try On; Glowify; Warby Parker; Zenni; Canfield VECTRA H2 and VISIA; Crisalix; Dolphin Imaging; 3Shape OrthoAnalyzer; OpenFace; Face++ Beauty Score; Betaface.

**Discovery:** iTunes Search API queries for "looksmaxxing", "face rating", "looksmax", "ascension looksmax", "golden ratio face", "face symmetry", "facial analysis", "jawline", "hairstyle try on", "beard", "glasses virtual try on", "skin analysis" and "aesthetica" (US storefront) [S35]; a Google Play search for "looksmax" [S73]; and web searches for "facial harmony analysis", "PSL calculator", "AI face rating" and similar terms.

**Evidence types:** official websites, FAQs and privacy policies; App Store and Google Play listings (descriptions, privacy labels, version history, review text visible on the public page); store screenshots, viewed for UI description only [S76]; vendor brochures; press and academic commentary; and one vendor-authored paper [S49].

**What we did not do** (per project rules): create accounts, pay for anything, upload any photo, bypass paywalls, or use any proprietary code. As a result:
- **Paywalled report contents are described only from public material** (vendor descriptions, screenshots, reviews). Screenshots are marketing images and may not match the shipped product.
- **In-app purchase price lists are no longer shown on App Store web pages** (checked in page HTML for Umax). Most prices below therefore come from user reviews and are labeled that way.
- **Reddit was not accessible.** Direct requests returned HTTP 403, and the search tool refuses the domain [S75]. No Reddit content is quoted. User sentiment comes from App Store, Google Play and Trustpilot reviews instead.
- **Unreachable on the access date:** facestat.com, betaface.com, esafety.gov.au, and some Medium and BusinessWire pages. Nothing is claimed from them.
- **Review quotes are individual anecdotes, not measurements.** We quote them only to show *recurring* complaint themes, and each theme rests on at least two independent reviews or products.
- **Rating counts** are US App Store counts from the iTunes lookup API, or Google Play counts, on 2026-12-02.

---

## 2. Market map

| Segment | Representative products | Typical input | Typical output | Business model |
|---|---|---|---|---|
| A. Premium human-curated report | QOVES | 6 specified photos + questionnaire [S1] | Long-form analysis, scores, protocol, visualizations, chat support | Annual membership [S1] |
| B. Mass-market AI rating / looksmaxxing | Umax, LooksMax AI, LooxUP, UCHAD, PSL, Ascension, LooksLab, JawMax, Facemetrics, "Aesthetica: AI Face Analysis" | 1–2 selfies (front ± side) | Overall score /10 or /100, "potential", sub-scores, tier, routine, generated "10/10 you" image | Weekly or annual subscriptions + consumable purchases |
| C. Measurement-first / privacy-first | Milly, Miroir, MeshScore, Symmi, Symme (hybrid) | 1 front selfie (Milly, MeshScore) or TrueDepth 3D scan (Symme) | Named measurements with reference ranges; some refuse to rate beauty | Subscription or lifetime unlock |
| D. Novelty golden-ratio / symmetry | FaceTag, BeautyScan, FaceScore, Face Symmetry, PrettyScale (web), Perfect Corp web demos | 1 front photo | Golden-ratio score, face shape, "face reading", celebrity look-alike | Ads + IAP, or free lead-gen |
| E. Human crowd rating | Photofeeler, FACESTAT (historical) | Any photo | Crowd scores per trait (with confidence intervals, in Photofeeler's case) | Credits or karma |
| F. Simulation / try-on | FaceApp, YouCam Makeup, FaceLab, Hairstyle Try On, Glowify, Moggr (hair), Warby Parker, Zenni | Photo or live camera | Edited image or AR overlay | Freemium subscription, or free (retail) |
| G. Clinical imaging & planning | Canfield VECTRA H2, VISIA; Crisalix; Dolphin Imaging; 3Shape OrthoAnalyzer | Controlled capture rigs, x-rays, 3D | Measurements, skin maps, surgical simulation, printed reports | Capital equipment / licences |
| H. Developer & research toolkits | OpenFace, Face++ Beauty Score, Betaface, Perfect Corp skin API | Image or video | Landmarks, pose, attributes, beauty score | Research licence / pay-per-call |

### 2.1 Scale indicators (as observed 2026-12-02)

| Product | iOS US ratings (avg) | Google Play | iOS first release → last update | Source |
|---|---|---|---|---|
| FaceApp | 1,793,069 (4.73) | 500M+ installs | 2017-01-24 → 2026-11-14 | [S29][S64] |
| YouCam Makeup | 156,425 (4.74) | 100M+ installs | 2014-08-13 → 2026-10-11 | [S30][S65] |
| Warby Parker / Zenni | 296,014 / 261,384 | — | — | [S32][S33] |
| **Umax** | 51,808 (4.56) | **10M+ installs, 402K reviews** | 2023-11-29 → **2024-06-28** (no iOS update in ~2.5 years) | [S5][S60] |
| LooksMax AI | 42,874 (4.52) | — | 2023-12-27 → 2024-04-04 | [S6] |
| LooxUP | 37,092 (4.54) | — | 2024-03-27 → 2026-08-03 | [S7] |
| JawMax | 15,205 (4.66) | — | 2025-03-07 → 2026-08-20 | [S12] |
| UCHAD | 13,255 (4.68) | 500K+ (listed developer "Mavtao") | 2025-09-11 → 2026-10-03 | [S8][S62] |
| PSL (IQ Labs) | 12,756 (4.69) | 1M+ | 2025-11-08 → 2026-11-16 | [S9][S63] |
| Ascension | 5,448 (4.78) | 50K+ | 2025-10-09 → 2026-10-18 | [S10][S61] |
| Moggr | 4,143 (4.79) | — | 2022-06-07 → 2026-07-10 | [S13] |
| Symme | 1,681 (4.77) | iOS only | 2025-06-11 → 2026-11-19 | [S14][S15] |
| FaceKit | 1,582 (4.69) | — | 2026-01-04 → 2026-11-23 | [S16] |
| "Aesthetica: AI Face Analysis" | 847 (4.41) | — | 2025-06-27 → 2026-09-28 | [S67] |
| Areum | 159 (**3.55**) | — | 2026-01-21 → 2026-10-08 | [S20] |
| Milly / Miroir | 71 / 245 | — | 2024 / 2022 → 2026-09 | [S17][S25] |
| QOVES | (web) Trustpilot 4.6, 882 reviews; claims "Trusted by 80,000+ people" | — | — | [S1][S4] |

High average ratings (≈4.5–4.8) are near-universal in segment B even though written reviews are often harsh. Several reviews describe in-app prompts that push for 5-star ratings: "ONLY RATING 5 STARS TO GET TO THE TOP" (Umax review title) [S5]; "starts by trying to push 5 star rating" (Facemetrics) [S28]; UCHAD "forces a rating before it opens for the first time" [S62]; MeshScore "forcing a review upon opening the app" [S19]. **Treat star averages in this category as weak evidence of quality.**

---

## 3. Product profiles

Each profile follows the same fields: features; UI and report design; measurement method; rating method; pricing; technical limits; reviews and complaints; accuracy and validation; imperfect images and angles; privacy; simulation; and lessons for Aesthetica ("Take" for what to emulate, "Avoid" for what not to do).

### 3.1 QOVES (qoves.com), segment A, premium hybrid human + AI report

- **Features.** An annual membership that bundles "A comprehensive facial analysis", "A personalized glow-up protocol", "Your biometric scores", "Before-and-after visualizations", "A protocol letter from our team" and "Constant messaging access to our care team", refreshed yearly [S1]. Assessments are grouped by region, each labeled with a count of "Assessments Available" (e.g., General Analysis 8; other regions 11–26). General analysis includes First Impression, Facial Masculinity/Femininity, Facial Averageness, Facial Proportions, Facial Symmetry and Perceived Youthfulness [S1]. Inputs: "Six specific angles of your face and head" plus demographics, lifestyle and goals [S1]. The privacy policy mentions photographs "from up to eight angles" [S2].
- **UI and report design (from homepage sample panels [S1]).** The visual language is clean and editorial (neutral palette, serif and sans pairing). Recurring widget types:
  - percentile sentences ("Brows fall in the top 20% for natural fullness", "Your eyebrow density is in the mid 40th percentile");
  - bipolar sliders with the user's position (e.g., "Lip Smoothness 56% … Rough (0%) … Smooth (100%)"; Feminine↔Masculine; Bold↔Subtle; Asymmetrical↔Symmetrical);
  - a facial-thirds bar chart comparing "Ideal", "YOU" and "Average" (sample values 0.31 / 0.38 / 0.31);
  - a metric chart ("AVERAGE WRINKLE DEPTH 25.00 µm", outer, mid and inner corner) with a plain-language "Explanation" ("…aligns with expectations for your age and demographic, falling on the lower end of our predicted range");
  - a "Closing Notes" narrative paragraph signed by the QOVES Team;
  - a multi-year biometrics trend chart ("With QOVES Recommendations" vs "Without QOVES").
  
  Reports and chat live in a web dashboard [S1].
- **Measurement method.** QOVES claims proprietary landmarking: "map 521 facial points" in one section, "We landmark 512 points" in the FAQ. It also gives two test counts: "more than 160 beauty tests" and "the 100+ aesthetic tests" [S1]. It says it accounts for ethnic background, lifestyle, ageing patterns and cultural standards [S1]. No validation data, error figures or landmark accuracy are published on the site. QOVES runs a research program (2026 studies on freckles and on AI vs human attractiveness ratings, with an Advarra IRB exempt determination) [S3].
- **Rating method.** "Qoves® scores and potential for improvement" and "biometrics" [S1]. The scoring model isn't published. QOVES explicitly rejects the golden ratio as "outdated frameworks … which modern aesthetic science has long moved past" [S1].
- **Pricing.** "Qoves Membership … / year", "One analysis per year. No hidden fees. Cancel anytime." The numeric price is rendered client-side and wasn't visible in the fetched page [S1]. Trustpilot reviewers mention "$150" and "£150" [S4]. Turnaround: "up to 28 days" [S1].
- **Limitations.** Slow turnaround (up to 28 days). Human-in-the-loop production ("combined with the hands-on work of our team"), with LLM-assisted writing ("we use tools like Claude to help articulate findings clearly") [S1]. No real-time capture guidance is described.
- **Reviews.** Trustpilot TrustScore 4.6 from 882 reviews (88% 5-star, 5% 1-star) [S4]. Praise: detail, support staff, non-surgical guidance. Complaints: "The visual changes they done to my face were completely unrealistic." (1-star, 2026-11-10); "Mostly an AI scam" (2-star, 2026-11-10); slow or poor support; disappointing hairstyle suggestions [S4]. A homepage testimonial praises that it was "flagging what filler can't safely fix instead of just pushing product" [S1].
- **Accuracy and validation.** "best-in-class precision" is claimed with no published evidence [S1].
- **Imperfect images and angles.** Mitigated by asking for six prescribed angles plus human review. No automated pose or perspective correction is described [S1].
- **Privacy.** The strongest policy in the consumer set [S2]:
  - facial images are treated as GDPR "special category" data and processed on explicit consent;
  - AI-training consent is opt-in **per order**, defaults to no, and lapses after 2 years (exception: the free hair analysis in the US);
  - images are retained for 2 years after last access or renewal, plus a 90-day grace period with deletion warnings;
  - a dedicated Illinois BIPA section;
  - hosting in the EU and US (Cloudflare, Hetzner).
  
  Processing is still cloud and human-reviewed.
- **Simulation.** "Before-and-after visualizations of your potential improvements"; the website discloses "Some images on this website are digitally generated" [S1].
- **Take / Avoid.** *Take:* region-grouped assessments with counts; percentile sentences; bipolar sliders with population context; a short plain-language explanation under every metric; a narrative summary letter; longitudinal tracking; non-surgical-first framing that says what *can't* be fixed; a granular consent model. *Avoid:* inconsistent headline numbers (521 vs 512; 160+ vs 100+); unvalidated precision claims; previews users judge unrealistic.

### 3.2 Umax ("Umax - Become Hot", Improvement Tech LLC), segment B

- **Features.** Selfie → analysis, where "*analysis results require subscription. Additional scans require additional purchase." [S5]. Version notes mention color analysis scanning, personal coaches, daily routines and progress pictures, "You can now generate images to see what you would look like as a 10/10!", and group scanning [S5].
- **UI (store screenshots [S76]).** Dark UI with purple accents. A "Ratings" card shows a circular face crop and six 0–100 scores with bars (Overall 86, Potential 95, Masculinity 82, Skin Quality 91, Jawline 92, Cheekbones 72). An "Overall score" screen shows a bell curve with a "You're here" marker and "Your overall is better than 81% of people". There is a "Glow up routine" checklist with streaks and a "You as a 10/10" generated glamour portrait. Save and Share buttons sit on every card.
- **Method.** Not published. Neither the website nor the listing describes landmarks, measurements or model provenance [S5].
- **Pricing.** Subscription plus consumables. Reviews: "you have to pay $5 PER SCAN" (2024-07-11); "I’m okay with the AI face ratings being $3 each" (2025-11-13) [S5]. Google Play reviewers report double charges and a paid "true potential" image that "never generated" [S60].
- **Reviews and complaints.** Inconsistency: "i submitted the same picture 3 times and almost every time a different number". Marketing: "Advertisement for this app just seems to straight up insult people, call them ugly, and then recommend their own app." Also crashes and failed image generation ("the 10/10 AI just doesn’t work") [S5][S60].
- **Accuracy.** No claims backed by evidence.
- **Imperfect images.** Nothing documented.
- **Privacy.** The policy (last updated 2023-10-16) says servers are in the US and lists "selfies" among collected data. It says "We will only keep your face scans for a maximum of one year". Elsewhere it lists biometric data as kept "As long as the user has an account with us", so the two statements conflict. Users under 18 are excluded [S57]. App Store label: "Photos or Videos" collected (not linked) [S5]. Google Play: 10M+ installs, 402K reviews [S60].
- **Simulation.** "You as a 10/10" generative image (paid) [S5][S60].
- **Take / Avoid.** *Take:* scannable sub-score cards and a population-distribution graphic. *Avoid:* unexplained 0–100 numbers, a paywall after capture, generative "10/10" fantasies, and insult-based acquisition.

### 3.3 LooksMax AI (Mnkybrain Labs) and LooxUP (DIALIGHT International), segment B

- **LooksMax AI.**
  - Upload photos → "analyze your traits" → "results and personalized advice".
  - Explicitly male-targeted ("Our focus is on aiding men…"). Mixes appearance with "becoming wealthy, gaining status, being rated" [S6].
  - Last iOS update 2024-04-04, with 42.9K ratings.
  - Reviews cite "$4 a month" and slow load times [S6].
  - Label: photos collected [S6].
- **LooxUP ("AI Face Rater").**
  - Analyzes "face shape, facial features, proportions, skin tone"; advises on skin care, hairstyle, clothing and accessories.
  - Includes "ranking of men in your area" [S7].
  - Pricing: weekly plan with a 3-day trial, or monthly [S7]. A reviewer says "it costs 10/week" [S7].
  - Key review (2024-11-07): "I do the same pose every time and score would vary from 6.7 to 8.4 it doesn’t accurately tell your eye width and size and can vary on different areas of your face depending on your distance from your face". The developer replied that it would "take them into consideration" [S7].
  - Another reviewer reports the same advice regardless of photo [S7].
- **Avoid.** Unvalidated decimals (e.g., 6.7 vs 8.4) that imply precision; distance sensitivity with no capture control; geographic ranking of users.

### 3.4 UCHAD ("See Your Potential", Promi LLC on iOS; "Mavtao" on Google Play), segment B

- **Features.** Free basic insights. Premium unlocks advanced analysis; a "Feature-level breakdown: jawline, eyes, skin, hair, symmetry"; improvement potential; an "archetype-style description"; "AI Portrait Generation"; an "Ascension Timeline Estimate"; and "CHAD Mode … objective analysis". Also daily check-ins and progress photos. Claims "5M+ scans" and "100,000+ users" [S8].
- **UI [S76].** Purple-black "gamer" style. Score tiles show tier labels (e.g., "86 · Chadlite", "Potential 98 · Chad"; elsewhere "89 Chad", "95 Gigachad"). There is a "30 DAYS UNTIL YOU ASCEND" countdown, a "See Yourself as a 10" generated image with a Share button, and an "AS SEEN ON ISHOWSPEED" influencer screenshot.
- **Pricing.** Subscription/IAP. A Google Play reviewer says "approximately $11.50 simply to find out how you look" [S62]. An iOS reviewer says the app "doesn’t show you score unless paying" [S8].
- **Complaints.** Paywall after scanning; forced rating before first use [S62]. One reviewer claims the capture view applies "a filter on that makes your face “inverted” when all it does is warp your face so you look worse than you really do" (an unverified claim, but it shows users notice and distrust capture distortion) [S8].
- **Privacy.** Label: photos collected (not linked); purchases and identifiers used for tracking [S8].
- **Avoid.** Incel-derived tier vocabulary as the primary UI, countdown "ascension" timelines, and influencer social proof aimed at teens.

### 3.5 PSL – Looksmax & Ascend (IQ Labs LLC), segment B

- **Features.** "Take two photos" (front and side); landmark tracing; ratios "grouped into four pillars" (Harmony, Angularity, Dimorphism, Features); "30+ detailed measurements from canthal tilt to skin quality"; "a ranked list of your strongest features and the ones holding you back"; a PSL rating on a "1-to-8" scale plus a "potential rating"; a daily routine with streaks and a goal date; an AI coach; AI previews ("a future you, a new haircut or beard, a leaner build"); a moderated community forum; 12 languages [S9].
- **UI [S76].** Dark cards ("PSL 5 · HTN", "Potential 7 · Chad"; Eyes 7 "Good", Midface 6, Lower/Upper third). Routine checklist (morning skincare, "Mewing drills", "Chin tucks"). "Ascend in 90 days or less" Day 1 / Day 90 split faces. A "See yourself at every level" grid of 1/5/8-PSL renders. A community feed. **The vendor's own screenshot shows a sample forum post reading "I'm: - 14 y/o" asking for "Bone mass advice?"** [S76].
- **Method claims.** "Recommendations draw on published research, not recycled forum advice" [S9]. No citations are visible publicly.
- **Pricing.** Subscription; "Additional scans and AI previews may require a separate purchase" [S9]. A reviewer reports "Total waste of $20" [S9].
- **Reviews.** "The rest of the advice … is all AI generated and is something you could get from a free ChatGPT prompt"; "This app is nearly all 10-15 year olds posting their childish faces asking for rates"; a paywall you "can’t click off of" [S9].
- **Privacy.**
  - Photos stored in Google Firebase; **OpenAI receives face photos, facial ratios and quiz answers**.
  - Retained while the account exists and destroyed "no later than three years after your last use".
  - Minimum age **13** [S59].
  - App Store label lists Health, Sensitive Info and Photos as *linked to you* [S9].
  - Google Play: 1M+ installs [S63].
- **Take / Avoid.** *Take:* grouping metrics into a few understandable pillars; ranked strengths and weaknesses. *Avoid:* a minimum age of 13, a community for minors, sending faces to third-party LLMs, and "every level" fantasy renders.

### 3.6 Ascension (Ascension Tech LLC), segment B (closest feature competitor)

- **Features.** Front + side photos. "528 facial landmarks" and "28 clinical metrics across front and side" in five groups: Eyes & Brow (5), Facial Proportions (7), Nose/Lips/Chin (4), Profile & Midface (6), Jaw/Chin/Neck (6) [S11]. Metrics are "scored from Excellent to Poor, drawn right onto your face". Outputs include "overall score, your tier, and the exact percentile"; an "Ascension Stack" improvement plan; daily exercises; a "3D Face Scan & Progress Tracking" (TrueDepth); an AI Coach; and an education center [S10]. The Android listing adds "Morph Visualization" [S61].
- **UI [S76].** Light, premium "editorial" look (serif italic accents). Screens include:
  - a card titled "AMONG YOUR PEERS – Your rating within your age cohort" reading "Top 13% ESTIMATED … 87TH PERCENTILE … AGES 13–15", current rating 6.7 and potential 7.1 on red→green gradient bars, and a "Facial balance" radar chart;
  - a side-profile photo with drawn angle annotations (e.g., 124.4°);
  - a "Canthal Tilt 6.3°" card with a reference-range bar;
  - a "Scan quality" and "Landmarks 528 … successfully detected" panel;
  - a plan split into "Do these consistently" and "Worth committing to" (haircut, brow grooming, "Midface-Enhancing Frames");
  - a "+2.3 average rating gain" claim;
  - a "Creative Studio – Imagine" panel with a before/after slider, "Try viral haircuts", Morph, and "Dating images – Get swipe-worthy dating pics".
  
  One screenshot carries the badge **"100% PRIVATE · ONLY ON YOUR DEVICE"**.
- **Method and rating.** "Calibrated on real human rater judgments, not just geometric rules"; "Every variable scored on a calibrated human-consensus scale"; "Every scan sharpens the model" [S11]. No dataset, rater count or validation is disclosed. The attractiveness studies cited on the site (e.g., labor-market papers) aren't validations of the app [S11].
- **Pricing.** Subscription. One reviewer reports a "$20" yearly offer appearing when dismissing the paywall [S10]. An Android reviewer paid "£10" [S61].
- **Reviews and complaints.**
  - Instability: "I went from the 80th percentile to the 20th and then to 65th percentile" [S10].
  - Wrong anatomy: "Said i had a heavily recessed maxilla when my forward growth is one of my strengths" [S10].
  - Photo lock-in: "if you ask to use a different photo … it will insist to use the photo that you posted before" [S10].
  - Harmful advice: "it told me to use liposuction for my neck and face fat" [S10]; "tries to sell you on sketchy meds" [S61].
  - Sex misclassification: "only a male analysis on my obviously female face" [S61].
- **Privacy: a contradiction.** The App Store description says "Every scan runs in under a second, on your device, so your photos never leave your phone" [S10]. The privacy policy (2026-04-22) says: "Front profile photographs — transmitted as encoded images to Google Cloud Platform (GCP) Cloud Functions for AI-powered rating analysis". It describes them as "not permanently stored". Derived metrics may be processed by OpenAI, and only side photos are "stored and processed entirely on-device" [S58]. The website says "Photos are encrypted in transit" [S11]. The policy's minimum age is 18 [S58], yet the vendor's own screenshot shows a percentile within the "AGES 13–15" cohort [S76].
- **Take / Avoid.** *Take:*
  - region-grouped metrics drawn on the photo;
  - a reference-range bar per metric;
  - a visible scan-quality and landmarks-detected panel;
  - a plan split into habitual vs one-off actions;
  - a before/after slider.
  
  *Avoid:*
  - unverifiable "only accurate" claims;
  - privacy marketing that contradicts the policy;
  - percentile instability;
  - surgical or pharmaceutical suggestions from an LLM coach;
  - auto-assumed sex.

### 3.7 Symme (Ilan Huche), segment C/B hybrid (best-in-class transparency among consumer apps)

- **Features.** Guided TrueDepth 3D scan (front and both profiles) feeding "SYM-01, Symme's rating engine, which takes 76 measurements across 8 facial areas and symmetry" [S15]. The listing says "100+ facial traits from 60+ precise measurements, grounded in 90+ peer-reviewed studies", with "a precise score, a clear explanation and its weight in your overall result" [S14]. It also offers a Studio (3D reconstruction, symmetry axes, "full potential" visualization, hairstyle try-on), a protocol (skincare actives, exercises), a nutrition plan, and a rescan every 7 days [S14][S15].
- **UI [S76].** Black-and-white photographic style. Tabs per region (Overview, Overall Face, Brows, Eyes, Nose, Cheeks) and a Front/Side toggle. Tiles: "TIER htn", "POTENTIAL chadlite", Overall 8.4, Eyes 8.6, Jaw & Chin 8.2, Skin 8.8. **The measurement list pairs the user's value with an ideal range and a red–yellow–green slider**: "Ramus Ratio 0.70x · Ideal 0.62x–0.75x · 10", "Gonial Angle 127° · Ideal 115°–130°", "Symmetry 0.2mm · Ideal 0.0mm–1.0mm". The profile image carries overlaid lines (ramus, gonial angle, "Chin projection +0.6 mm"). The protocol screen quotes the driving score ("With a skin score of 5.3 …").
- **Method.** "compares each measurement … with an ideal range set separately for men and women, drawn from published facial-measurement research such as Farkas's anthropometric norms, Ricketts's E-line and Goode's nasal projection ratio"; "SYM-01 uses fixed formulas: the same face in the same conditions gets the same rating" [S15]. Weights aren't disclosed on the website, though the listing says each trait's weight is shown in-app [S14][S15].
- **Imperfect images.** "A measurement the scan can't read reliably, because of hair over the hairline or a turned head for example, is held back rather than guessed. Light, pose and expression still matter, so follow the in-app scan guide." [S15]. The listing claims depth data avoids "lens distortion or lighting bias" [S14]. That claim is unverified, and the website itself concedes light and pose matter.
- **Inconsistencies.** "1,220-point mesh" (website) vs "1,300 depth points" (listing) [S14][S15]. (1,220 matches the vertex count of Apple's ARKit face mesh; this is our inference.)
- **Pricing.** Weekly or yearly subscription; prices aren't listed [S15]. Review: "What’s the point of having a pay wall" [S14].
- **Privacy.** Hybrid. The 3D scan and point detection run on device, but "your scan photos and face points are sent over an encrypted connection to our hosting provider; the photos are deleted as soon as the analysis completes". Face data is "never used to train AI models". The optional potential image is generated by fal.ai only after explicit permission [S15].
- **Take / Avoid.** *Take:* value + ideal range + per-metric score rows; withholding unreliable measurements; sex-specific norms with named literature; deterministic scoring; an explicit statement of what leaves the device. *Avoid:* forum tier slang ("htn", "chadlite"); unverified "no lens distortion" claims; numeric inconsistencies.

### 3.8 Areum (Bounty Studio), segment B with a distinct methodology

- **Method.** "We asked real people one question, 'which of these two faces is more attractive?', and trained a machine learning model on 10,000,000+ of their answers"; an Elo analogy; a model called "Seonho-1" that "rates your 3D scan against the whole dataset" [S20]. It criticizes competitors: "Generic AI apps are ChatGPT wrappers. The same face gets a different number every time." [S20].
- **UI [S76].** Light, airy design with a masked face crop. "Rating 4.5/10", "Most attractive to … Hispanics 4.7 / Women 4.6", "ELO 489", a percentile curve, an in-app voting screen ("Who's more attractive?" with two strangers' photos), and **an ethnicity breakdown and age breakdown of who rates the user higher**.
- **Pricing and complaints.** Rated 3.55. "charge you 34 dollars just to give you a report"; "Why the heck would I pay $35 for ONE report?"; "textbook data farming (and your facial recognition should not be data you want farmed)"; the voting photos "were bizarre" [S20].
- **Privacy.** "Your 3D scan stays on your device" [S20]. The label still lists Photos or Videos and Sensitive Info as collected (not linked) [S20].
- **Take / Avoid.** *Take:* pairwise-comparison data is a defensible way to model aggregate preference, and a demographic-conditional view acknowledges rater heterogeneity. *Avoid:* exposing other users' faces for voting; per-ethnicity attractiveness rankings (high risk of harm); high per-report prices with no validation published.

### 3.9 Measurement-first, privacy-first apps: Milly, Miroir, MeshScore, Symmi Face (segment C)

- **Milly – Measure Face Offline.** "45+ facial measurements", each with "a detailed description and an ideal reference value"; "Instant replay for reviewing every measurement"; a "Face editor for creating custom measurements". "Milly performs every measurement completely offline. Your photos and face data never leave your device." It "doesn't evaluate overall facial beauty, as the attractiveness of features, shapes, and types is entirely a matter of personal preference." Monthly, annual or lifetime pricing. Label: "Data Not Collected" [S17]. A reviewer asks for side-profile measurement, so profile analysis is missing [S17].
- **Miroir – Golden Ratio Face** (same developer). On-device ML; "Auto-rotates and aligns your face for consistent measurements"; replay of each measurement; golden-ratio reference values; refuses to evaluate beauty. Moved from ads to paid, which a reviewer resented [S25].
- **MeshScore.** 15 measurements (symmetry, thirds, canthal tilt, jaw angularity, FWHR). "Reference profiles that adjust for age, ethnicity and the look you're comparing against". "Scan history saved on your iPhone". "Your photos and measurements are analyzed and saved only on your device and are never uploaded." Its caveat is the most honest in the category: "Attractiveness is personal and cultural, and results vary with lighting, angle and expression." A reviewer reports "$6 just to get a scan" and a forced review prompt [S19].
- **Symmi Face.** "Privacy-first - all analysis happens on your device"; symmetry scores; positioned also for "Improving photo angles and lighting" [S18]. Small (41 ratings).
- **Take / Avoid.** *Take:* the on-device promise as a headline feature; replaying how each measurement was taken (landmarks → line → value); a user-defined measurement editor; selectable reference populations; refusing to equate ratios with beauty. *Avoid:* no profile analysis; still no pose or perspective correction; golden-ratio "ideal" values with no evidence base.

### 3.10 Other segment-B and segment-D apps (short profiles)

- **"Aesthetica: AI Face Analysis"** (Talip Serhat Kildaci; aifacerating.com).
  - Overall 1–10, face shape, top strengths, and "the area with the most room to improve" are free.
  - Premium: 8 area scores (jawline, skin, eyes, smile, face shape, symmetry, hair, lifestyle), "potential score", and a morning and night routine.
  - Includes a "story-ready card" for sharing.
  - "Your photo is sent over an encrypted connection for AI analysis. Your scan history is stored on your device, not in an account." Label: "Data Not Collected" [S67].
  - This is consistent with Apple's definition of "collect", which excludes data kept only as long as needed to service a request in real time [S77].
  - **Name collision with our product** (see §6, item P0-7).
- **FaceRate (Renaissance Apps).**
  - Front + side photos; ratings out of 10 for nose, jaw and chin, skin, smile, teeth and lips, eyes and brows; suggestions including "posing, and lighting"; weekly plan; AI coach.
  - **One-time lifetime purchase.**
  - "Photos are sent securely for AI analysis and are not retained by FaceRate's analysis service"; history stays on device.
  - Honest disclaimer: results "may change with lighting, angle, expression, and camera setup."
  - Reviews: "Take the Same Picture and flip it horizontally and you will get different scores"; "most of the time it just gives you a 7!"; a "monkey face" still rated "good looking" [S21].
- **Facemetrics AI.** "uses 468 points" (468 is the MediaPipe Face Mesh landmark count; our inference); symmetry, jaw sharpness, eye tilt; "metric-based assessment … similar to PSL scores"; progress graphs. Mixed reviews ("Free scans" vs "tells you nothing" without paying) [S28].
- **Moggr.** Skin quality, apparent age, masculinity/femininity; symmetry per feature ("my face is only 58% symmetrical", per a review); "Da Vinci's golden ratio, divided into three equal parts"; mid-face "ideal 1:1"; "most photogenic side"; 50 hairstyles try-on with "8 advanced AI models". Label: user content may be used for tracking [S13].
- **JawMax.** Jaw scan + exercises (chewing, mewing, clenches) + nutrition; "Aesthetic Score System – Receive non-medical aesthetic ratings for motivation". Label: "Data Not Collected". A reviewer spent "30 bucks" [S12].
- **LooksLab.** AI rating + mewing/jawline/debloat routines; claims "Most users see visible changes within 2-3 weeks". Reviews: "$20 a week", "the $1 three day trial … starts charging you $80 a month", and an extra "$17" to unlock results after a yearly plan [S69].
- **FaceKit.** 3D face scan; symmetry and ratios; a score out of 100. A review says an update removed the breakdown ("all I get is a score /100 with nothing else"). Label: Photos and "Body – Head" linked to identity [S16].
- **Looksmaxxing – PSL Face Rating (ProdigyAI).** Subscription required for results; review: "Charged my card again even after I cancelled the subscription" [S27].
- **Caarisma (ICA Aesthetic Navigation GmbH).** "over 200 facial landmarks"; a "Facial Aesthetic Index"; treatment recommendations; a vetted expert network (clinic lead-gen); precise location and sensitive info linked to identity [S68].
- **FaceTag.**
  - Beauty score; face shape; face "type" (Cool/Cute/Elegant/Fresh); ratios compared "to the average face" [S23].
  - Reviews: "This app doesn’t measure how beautiful you are, it measures how average your individual features are"; same selfie scored 86 then 77; a pre-surgery photo scored 92 vs 87 after.
  - A user describes it as bad for self-esteem ("it made me think I would have to fly to South Korea and get double jaw surgery") [S23].
- **BeautyScan.** Golden-ratio mask, attractiveness score, and "insights into … your personality, your love, your health, your wealth, your ethnicity" (physiognomy). A review notes "Male faces are rated using the female mask" [S22].
- **FaceScore / Golden Ratio Face Analyzer AI.** Golden-ratio closeness score; personal color; celebrity look-alike; AI chat; on-screen guide lines. A review says look-alikes and scores seemed designed "to make you feel good so you buy" [S24].
- **Face Symmetry: nobody's perfect.** Left/left and right/right mirror composites. Reviews: "If your head is slightly turned or if your device is not straight, the mirrored images come out a little wonky." [S26].
- **PrettyScale (web).** "Rate my face 1-100"; the user places facial key-points; hand-crafted rules [S48][S49]. "Your information and uploaded photos are not saved or shared." It warns people with low self-esteem not to take the test [S48]. Photofeeler (a competitor) argues PrettyScale measures too few points and overweights symmetry [S52]. A vendor-authored paper cites a third-party study showing **53% correlation** with human ratings on the London Faces dataset (hotness.ai 52%; Photofeeler-D3 81%) [S49].
- **Perfect Corp web tools (PSL Scale Calculator, Facial Harmony Test).**
  - Front photo; ~10 ratios shown as "Your Ratio" vs a "Golden Ratio" target with Short/Balanced/Long labels; "Recommended Looks" and makeup tips [S37][S38].
  - Capture guidance: "face the camera at eye level in soft, even light", "A neutral expression and hair pulled back", "Avoid heavy filters, angled shots, or accessories" [S37][S38].
  - Honest framing: "The PSL scale is built on forum consensus, so ratings swing with who is rating." [S37].
  - Storage isn't stated.

### 3.11 Human crowd rating: Photofeeler and FACESTAT (segment E)

- **Photofeeler.**
  - Real voters rate dating photos on "smart, trustworthy, and attractive", and business photos on competent, likable and influential. Free by voting, or paid credits [S50].
  - **Best-practice uncertainty UX:** scores are "standardized" 1–10. "Your score takes into account the voting style of each person who gave you feedback." Faded bar segments show confidence intervals, "the range in which Photofeeler is fairly certain your "true" score lies". Low-vote tests are labeled "Rough" because "it's not statistically significant yet" [S51].
  - Its research paper claims the Photofeeler-D3 model is "as accurate as 10 human votes" [S49]. This is company-authored, not independently replicated.
  - It frames scores as impressions *of the photo*, not of the person ("Scores change with every photo") [S50].
- **FACESTAT (historical, ~2008).** A website letting users "rate (and be rated on) attractiveness, occupation, political leanings", billed as "market research for the individual" [S53]. The site was unreachable on the access date. Lesson: crowd rating of strangers raised the same consent and harm questions that persist today.
- **Take.** Confidence intervals; a "Rough" state; rater-bias normalization; framing scores as photo impressions; a choice of trait dimensions beyond "attractive".

### 3.12 Skin analysis: Perfect Corp AI Skin Diagnostic and YouCam (segments F and H)

- **Features.**
  - Detects "15+" concerns: wrinkles (periocular, nasolabial, marionette, glabellar, forehead, crow's feet), spots, dark circles, radiance, eye bags, tear trough, redness, pores, texture, oiliness, moisture, firmness, acne and droopy eyelids, plus 8 skin types and "skin age".
  - Offered on web, app, kiosk and as an SDK/API; uses front, left and right captures for "180° Full Face Mapping" [S36].
  - YouCam Makeup users mention a free "skin score" with product recommendations [S30].
- **Accuracy claims.**
  - "delivers dermatologist-grade results with 95% clinical accuracy".
  - "Trained on over 70,000 medical-grade data points, ensuring a 95% test-retest reliability rate".
  - "over 80% correlation with physician evaluations".
  
  The page treats *reliability* and *accuracy* as the same thing, and the linked "medical study" isn't described (design, sample size, authors) [S36].
- **Capture handling.** No public face-position or lighting check is described; the page claims performance "even in varying conditions" [S36].
- **Privacy.** "Scalable cloud-based infrastructure" [S36]. YouCam Makeup's App Store label lists photos *linked to you* and tracking including location [S30].
- **Take / Avoid.** *Take:* a granular concern taxonomy with sub-regions (e.g., wrinkle subtypes) and a separate test-retest metric. *Avoid:* calling reliability "accuracy".

### 3.13 Appearance simulation and try-on (segment F)

- **FaceApp.**
  - "More than 60 highly photorealistic filters": "Add a beard or mustache", "Change your hair color and hairstyle", "Add volume to your hair", makeup, "Smooth wrinkles", "Easily enlarge or minimize facial features", and an "Easy Compare tool at every step" [S29].
  - Processing: cloud (Google Cloud Platform and AWS). Photos are deleted "within 24 to 48 hours after the photograph or video was last edited", and users can request removal in-app (policy updated 2024-11-04) [S39].
  - Scale: 1.79M iOS ratings and 500M+ Android installs [S29][S64].
  - A reviewer celebrates using it to sculpt jawline, cheekbones and nose and calls themselves "the catfish queen" [S29]. This shows the line between simulation and deception that Aesthetica's simulation framing should respect.
- **YouCam Makeup (Perfect Mobile Corp).** Live and photo makeup try-on, "Face Shaper" (including left/right brow symmetry adjustment), "AI Facelift", skin smoothing, hair, outfits, nails, video retouch and an AI beauty agent. The listing says "*All images on this page were enhanced with AI" [S30]. 100M+ Android installs [S65].
- **Hairstyle Try On (KBMSoft, since 2008).**
  - Template overlays: "33 free hairstyles", "more than 750 hairstyles in total" in paid packs, "More than 50 different hair color options"; the user fits the hair by dragging.
  - "Understand what suits your face shape" [S31].
  - Label: "Data Not Collected".
  - A reviewer explicitly prefers it to AI apps: "who does NOT take any of your info… the app does not distort your face or add make up or do anything weird like that like AI apps" [S31].
- **Glowify.** Generative hairstyles, colors, makeup, outfits, "glasses, mustaches", plus "AI Face Shape & Seasonal Color Analysis" [S34]. Reviews report the following [S34]:
  - "About half the images didn’t really change from original image";
  - "It doesn’t do any facial analysis to help you find good styles for your face shape";
  - "You can’t generate an image with a different hair style AND a different hair color";
  - renders stopped after a few images during the trial.
- **FaceLab (Lyrebird Studio).** Face age, AI haircut and similar filters; 50M+ Android installs. Its Google Play Data safety section says "Data can’t be deleted" [S66].
- **Moggr hair try-on.** 50 hairstyles via "8 advanced AI models" [S13].
- **PSL, UCHAD, Umax, Ascension, Symme** add generative "potential", haircut, beard or "10/10" images (see the profiles above).
- **Warby Parker (glasses).**
  - AR try-on built on ARKit (TechCrunch 2019: "iPhone X or later"), placing frames to "match up with all their facial curves, and the placement of the ears, eyes and nose" [S72].
  - The current listing adds an AI frame "Advisor", pupillary-distance (PD) measurement "no card or ruler necessary", and frame-width finding [S32].
  - Privacy: "We do not save or store any face scan data for any user or share with any third-parties." [S32].
- **Zenni (glasses).**
  - "3D Virtual Try-On" in real time via the camera [S33][S70].
  - "Enter your Pupillary Distance (PD) or use our built-in PD tool to improve the scale accuracy" [S70]. This is an example of using a known metric quantity to fix scale.
  - Try-on media is "stored locally in your browser's cache" and "will not be uploaded anywhere" [S70].
  - Its earlier try-on vendor Ditto faced a 2021 Illinois BIPA class action alleging it "lacks retention schedules" (an allegation; the outcome wasn't verified) [S71].
- **Take / Avoid (simulation).** *Take:*
  - identity-preserving, local rendering;
  - template or parametric edits that don't touch the rest of the face (the KBMSoft praise);
  - a before/after compare at every step (FaceApp);
  - metric scale from PD or other known dimensions (Zenni, Warby Parker);
  - 3D-aware placement for glasses (Warby Parker);
  - combining hair, beard and glasses in one render (Glowify's missing capability).
  
  *Avoid:* generative global re-renders that change identity, "10/10 you" framing, and paid renders that fail silently.

### 3.14 Clinical imaging and planning (segment G)

- **Canfield VECTRA H2 (3D).**
  - Capture: "Stereophotogrammetry", "2.0 milliseconds capture time", 1.2 mm 3D resolution, on-board flash and clinical lighting.
  - Analysis: 3D skin analysis (spots, wrinkles, texture, pores, brown and red areas); automated measurements; color-map volume difference; "Markerless Tracking" of skin stretch and lift.
  - Simulation: optional **Face Sculptor** (rhinoplasty, chin augmentation and liposuction, injectables, face lifts, lip augmentation, resurfacing).
  - ViewMyConsult patient portal; quote-based pricing [S40].
- **Canfield VISIA.**
  - Standardized capture under "Standard, cross-polarized and UV lighting", with a three-position headrest, fixed chinrest and motorized height adjustment.
  - Measures spots, wrinkles, texture, pores, UV spots, brown spots, red areas and porphyrins; 3D contour and volume; "TruSkin Age".
  - Side-by-side and slider comparisons over time; **personalized printed reports**; a 200+ product and treatment library [S41].
- **Crisalix.**
  - 3D simulation from "3 pictures of your face or body with a mobile phone or camera".
  - Patient "one-off payment from only 44 USD"; surgeon plans.
  - Disclaimer: "Crisalix serves visualization and illustrative purposes only" and "does not endorse or guarantee any outcome" [S42].
- **Dolphin Imaging (orthodontic and surgical).**
  - "More than 400 lateral analyses" (Ricketts and others), frontal analyses, customizable norms.
  - "Easily overlay tracings over the patient’s lateral photograph"; images shown "life size with simple calibration"; photos aligned "in one single screen".
  - Treatment Simulation with soft-tissue profile alteration, growth simulation and "Movie Morphing" (brochure rev. 07/2020) [S43].
- **3Shape OrthoAnalyzer.** No public documentation of its facial-photo analysis features was found on the access date. It is listed as unknown.
- **Take.** Standardized capture (head positioning, controlled multi-mode lighting); calibration to real-world scale; registration and side-by-side longitudinal comparison; printed reports for consultations; "illustrative only" language for simulation; named, citable analysis systems (e.g., Ricketts) with customizable norms.
- **Gap that consumer products don't fill.** Clinical-grade rigor isn't available to individuals. Hardware is quote-based and sold to practices [S40][S41][S43]. No consumer app reproduces calibration or standardized lighting in software.

### 3.15 Developer and research toolkits (segment H)

- **OpenFace (CMU MultiComp Lab).**
  - "facial landmark detection, head pose estimation, facial action unit recognition, and eye-gaze estimation" [S44].
  - **Licence:** "ACADEMIC OR NON-PROFIT ORGANIZATION NONCOMMERCIAL RESEARCH USE ONLY". Commercial use requires a CMU licence [S44][S45].
  - **Implication for Aesthetica: it can't ship inside a commercial app without a licence.**
- **Face++ (Megvii) Beauty Score.** Cloud API to "Compute beauty scores for detected faces from both male's and female's perspective". Claims to "Adapt to Various Lighting Scenes". Free tier plus pay-as-you-go. **No method or validation is published on the product page** [S46].
- **Betaface.** The official site was unreachable (HTTP 503 or connection failure) on the access date [S47]. No claims are made.

---

## 4. Cross-cutting analysis

### 4.1 What the category does well

1. **Low-friction capture → instant, legible output.** Two photos and seconds of waiting produce a scannable card of sub-scores (Umax, UCHAD, PSL, Ascension) [S5][S8][S9][S10][S76].
2. **Region-grouped structure.** QOVES (assessments by region with counts), Ascension (5 regions, 28 metrics), Symme (8 areas, tabs per region) and PSL (4 pillars) all make dozens of metrics navigable [S1][S11][S15][S9].
3. **Value-plus-reference displays.** Symme's "0.70x · Ideal 0.62x–0.75x" slider rows and Ascension's reference-range bar ("Canthal Tilt 6.3°") make individual measurements interpretable [S76]. Milly and Miroir attach "a detailed description and an ideal reference value" to every measurement and let users replay how it was measured [S17][S25].
4. **Population context.** Percentiles and distribution graphics (QOVES "top 20%", Umax bell curve, Ascension and Symme percentiles) [S1][S76].
5. **Actionability.** Plans split into daily habits vs one-off changes (Ascension's "Do these consistently" / "Worth committing to"), with recommendations explicitly tied to a score (Symme: "With a skin score of 5.3 …") [S76].
6. **Longitudinal tracking.** Progress photos, rescans and trend charts (QOVES multi-year biometrics, UCHAD and PSL progress, Symme's 7-day rescans) [S1][S8][S9][S15].
7. **Honest framing exists, though rarely.** QOVES explains what *not* to fix ("slight facial asymmetry is perfectly normal … should not be corrected") [S1]. MeshScore says "Attractiveness is personal and cultural" [S19]. Milly and Miroir refuse to rate beauty [S17][S25]. Perfect Corp notes that PSL "ratings swing with who is rating" [S37]. Photofeeler frames scores as photo impressions [S50].
8. **Privacy-first niche exists and is marketable.** Milly ("Your photos and face data never leave your device"), MeshScore ("never uploaded"), Hairstyle Try On (praised by reviewers for collecting nothing), and Zenni's local browser cache [S17][S19][S31][S70].
9. **Clinical tools set the rigor bar.** Standardized lighting and head positioning, calibration, 3D, registered longitudinal comparison and printed reports [S40][S41][S43].

### 4.2 Systematic weaknesses (with evidence)

| # | Weakness | Evidence (examples) | Prevalence |
|---|---|---|---|
| W1 | **Unexplained, opaque scores.** Overall numbers come with no decomposition, formula, training data or validation. | Umax's 0–100 scores have no published method [S5]. Ascension and Areum claim "human consensus" or "10M+ votes" without disclosing a dataset or validation [S11][S20]. Face++ publishes no method [S46]. Academic critique: scores "based on obscure calculations" [S54]. | Nearly all of segment B. Partial exceptions: Symme (named norms, fixed formulas), Milly (per-measurement references). |
| W2 | **Non-repeatable results.** The same photo, a flipped photo, or the same pose gives different scores. | Umax: the same picture 3 times gave different numbers [S5]. LooxUP: 6.7–8.4 at the same pose [S7]. Ascension: 80th → 20th → 65th percentile [S10]. FaceTag: 86 vs 77 for the same selfie [S23]. FaceRate: flipping or changing device changes the score [S21]. Areum's own marketing: "The same face gets a different number every time" (said of competitors) [S20]. | Widespread. No vendor publishes test-retest figures except Perfect Corp, for skin [S36]. |
| W3 | **No pose handling.** Yaw, pitch and roll aren't measured, corrected or disclosed. | Face Symmetry: "If your head is slightly turned … wonky" [S26]. Ascension won't accept a better photo [S10]. Only Miroir (in-plane auto-rotation) and Symme (withholds turned-head measurements) do anything automated [S25][S15]. | Almost universal in 2D apps. |
| W4 | **No perspective or lens-distortion handling.** Camera distance and focal length change facial proportions in selfies; consumer 2D apps ignore this. | LooxUP review: results vary "depending on your distance from your face" [S7]. FaceRate admits results change with "camera setup" [S21]. Only metric-3D (VECTRA, TrueDepth try-on) or calibration (Dolphin, Zenni PD) addresses scale or perspective [S40][S43][S70]. Symme *claims* depth avoids "lens distortion" without evidence [S14]. | **No consumer 2D app found that detects or corrects perspective distortion.** This is a clear white space for Aesthetica. |
| W5 | **Lighting not handled.** No exposure or white-balance checks, and no shadow-aware measurement. | LooxUP: "the flash makes everything pop" [S7]. MeshScore and FaceRate only disclaim it [S19][S21]. Standardized lighting exists only in VISIA and VECTRA [S41][S40]. | Universal in consumer apps. |
| W6 | **Cloud upload of faces, sometimes contradicting marketing.** | Ascension: "never leave your phone" vs front photos to GCP [S10][S58]. PSL: photos to OpenAI, up to 3-year retention, age 13+ [S59]. Umax: face scans up to 1 year, with conflicting retention language [S57]. A third-party (competitor-authored) audit found 19 of 24 face-rating apps declare tracking and 15 of 24 declare photo collection [S56]. Apple's definition lets real-time cloud processing be labeled "Data Not Collected" [S77]. | Majority. Fully local: Milly, Miroir, MeshScore, Symmi, Hairstyle Try On. |
| W7 | **Subscription dark patterns.** Paywall after the scan, forced reviews, weekly plans, trial traps, add-on fees, billing after cancellation. | "doesn’t show you score unless paying" (UCHAD) [S8]; a paywall you "can’t click off of" (PSL) [S9]; "$5 PER SCAN" on top of Pro (Umax) [S5]; "$1 three day trial … $80 a month" plus $17 (LooksLab) [S69]; "$34/$35 for ONE report" (Areum) [S20]; "Charged my card again even after I cancelled" [S27]; forced rating prompts [S19][S62]; "burn through the 'complimentary' reviews so as to push the user to pay" [S24]. | Pervasive in segment B. Counter-examples: FaceRate (one-time lifetime) [S21], Milly and Miroir (lifetime option) [S17][S25]. |
| W8 | **Generic or LLM-generated advice, sometimes harmful.** | PSL: advice "you could get from a free ChatGPT prompt" [S9]. LooxUP gives the same advice for different photos [S7]. Ascension's coach suggested "liposuction" [S10]; "sketchy meds" [S61]. Ascension and PSL route metrics or photos through OpenAI [S58][S59]. QOVES uses Claude for writing [S1]. | Common. |
| W9 | **Unvalidated or inflated accuracy claims; internal numeric inconsistencies.** | "THE ONLY ACCURATE FACIAL analysis on the market" (Ascension) and "The only accurate attractiveness rating" (Areum) [S76]. "clinical-grade metrics" [S10]. Perfect Corp's "95% clinical accuracy" = test-retest reliability [S36]. QOVES 521 vs 512 landmarks and 160+ vs 100+ tests [S1]. Symme 1,220 vs 1,300 points and 60+ vs 76 measurements [S14][S15]. "+2.3 average rating gain" (Ascension) [S76]. | Pervasive. |
| W10 | **Demographic mishandling.** | Female user received "only a male analysis" (Ascension) [S61]. "Male faces are rated using the female mask" (BeautyScan) [S22]. Areum ranks users by rater ethnicity [S76]. On the positive side: MeshScore lets users choose reference profiles by age, ethnicity and look [S19], and Symme uses sex-specific ranges [S15]. | Common. Few products let users choose the reference population. |
| W11 | **Golden-ratio and physiognomy pseudoscience.** | BeautyScan reads "personality … love … health … wealth" from faces [S22]. Golden-ratio "ideals" in FaceScore, Moggr, Perfect Corp demos, Milly and Miroir [S24][S13][S37][S17][S25]. QOVES itself calls the golden ratio outdated [S1]. Third-party research shows weak correlation for a ratio-rule tool (PrettyScale 53%) [S49]. | Segment D and parts of B and C. |
| W12 | **Minors and wellbeing risks.** | PSL's minimum age is 13 and its own screenshot shows a "14 y/o" forum post [S59][S76]. A PSL reviewer says the community is "nearly all 10-15 year olds" [S9]. Ascension's screenshot shows an "AGES 13–15" cohort despite an 18+ policy [S58][S76]. Age ratings of 4+ or 12+ on rating apps [S8][S10][S14]. Academic commentary warns of a "potential radicalisation pipeline into extremist incel worldviews" and "monetising insecurities" [S54]. A psychiatry faculty member says "AI face-rating tools may increase appearance anxiety" [S55]. A FaceTag user describes spiralling self-comparison [S23]. | Endemic in segment B. |
| W13 | **Simulation quality and honesty.** | QOVES visuals called "completely unrealistic" [S4]. Umax "10/10" never finishes generating [S5][S60]. Glowify: half the outputs unchanged; can't combine hairstyle and color [S34]. Generative "10/10 you" and "every PSL level" images present fantasy as potential [S76]. QOVES documents LLM "identity loss" [S1]. | Common in generative simulation. |
| W14 | **No uncertainty or quality communication.** | Only Photofeeler shows confidence intervals and a "Rough" state [S51]. Symme withholds unreliable measurements [S15]. Ascension shows a scan-quality panel and labels its percentile "ESTIMATED" but gives no ranges [S76]. Nobody shows per-measurement error bars. | Near-universal gap. |
| W15 | **Weak export and reporting.** | Consumer apps use social "share cards" (Umax, UCHAD, Ascension, "Aesthetica: AI Face Analysis") [S76][S67]. Only clinical VISIA offers printed reports [S41]. QOVES reports are downloadable from the dashboard (format unstated) [S2]. | Almost no consumer PDF export. |
| W16 | **Video and multi-frame input unused for analysis.** | Live camera is used only for AR try-on (Warby Parker, Zenni, YouCam) and clinical capture (VISIA video mode) [S32][S70][S30][S41]. No analysis app aggregates frames to reduce noise. | Universal gap. |

### 4.3 Privacy landscape summary

- **Fully local (vendor-stated):** Milly, Miroir, MeshScore, Symmi Face, Hairstyle Try On; Zenni try-on (browser cache) [S17][S25][S19][S18][S31][S70].
- **Hybrid:** Symme (3D on device; photos and points sent to host, then deleted), Ascension (side photo local; front photo to GCP; metrics to OpenAI), Areum (3D scan on device; label lists photos and sensitive info) [S15][S58][S20].
- **Cloud with retention:** QOVES (2 years + grace; opt-in training), Umax (≤1 year; conflicting statement), PSL (Firebase + OpenAI; ≤3 years after last use), FaceApp (24–48 h), Crisalix (account upload), Perfect Corp (cloud API) [S2][S57][S59][S39][S42][S36].
- **Label caveat:** under Apple's definition, real-time cloud processing without retention can be labeled "Data Not Collected" [S77]. "Aesthetica: AI Face Analysis" both sends photos for cloud analysis and carries that label [S67]. **A label is therefore not evidence of on-device processing.** Aesthetica should make a stronger, testable claim (see P0-4).

### 4.4 Pricing landscape (observed 2026-12-02; mostly from reviews)

| Model | Examples |
|---|---|
| Weekly subscription (often with trial) | LooxUP (weekly with 3-day trial; review "10/week") [S7]; LooksLab ("$20 a week", "$1 three day trial") [S69]; Symme (weekly or yearly) [S15]; Areum (weekly plan) [S20]; The Conversation reports "around A$6" weekly as typical [S54] |
| Subscription + consumables | Umax ("$5 PER SCAN", "$3 each") [S5]; PSL (separate purchases for scans and AI previews) [S9] |
| Per report | Areum ("$34"–"$35") [S20]; UCHAD (~$11.50, Google Play review) [S62] |
| Annual membership with human service | QOVES ("/ year"; reviewers ~$150/£150) [S1][S4] |
| One-time / lifetime | FaceRate (lifetime) [S21]; Milly and Miroir (lifetime option) [S17][S25]; Hairstyle Try On (packs, "~$5" per review) [S31] |
| Free (retail lead-gen) | Warby Parker, Zenni try-on [S32][S33]; Perfect Corp web demos [S37] |
| Professional | VECTRA and VISIA (quote), Dolphin (licence), Crisalix (from 44 USD patient one-off; surgeon plans) [S40][S41][S43][S42] |

---

## 5. UI and report patterns: emulate vs avoid

### 5.1 Patterns worth emulating (with origin)

| Pattern | Seen in | Adaptation for Aesthetica |
|---|---|---|
| Measurement row = **value + reference range + colored slider + score** | Symme ("Ramus Ratio 0.70x · Ideal 0.62x–0.75x") [S76]; Ascension reference bar [S76] | Add an **uncertainty band** on the slider and a **reliability badge** per row (see P0-1) |
| **Replay how a measurement was taken** (landmarks → line → value) | Milly and Miroir "Instant replay" [S17][S25] | Tap any metric to see the landmarks and the construction lines on the user's photo, plus the formula |
| **Withhold rather than guess** | Symme [S15] | Generalize: every metric gets *Reliable / Low confidence / Not measurable from this photo (reason)* |
| **Confidence intervals and a "Rough" state** | Photofeeler [S51] | Show intervals on the attractiveness estimate and on measurements; label low-quality inputs "Preliminary" |
| Region tabs plus front/side toggle | Symme, Ascension [S76] | Same, plus "3/4 view" when available |
| Percentile sentence plus bipolar slider with population context | QOVES [S1] | Always name the reference population and sample size used for the percentile |
| Plain-language "Explanation" under each metric | QOVES [S1]; Symme "every measurement explained" [S15] | Template: what it is → your value → typical range → how reliable → whether it is changeable |
| Narrative summary letter | QOVES "Closing Notes" [S1] | A locally generated, template-grounded summary (no cloud LLM) |
| Plan split into habits vs one-time changes | Ascension [S76] | Add an evidence grade and expected effect size per recommendation |
| **Scan-quality panel** | Ascension ("Scan quality", "528 … successfully detected") [S76] | Expand into a Capture Quality report: pose angles, estimated camera distance and focal length, lighting and exposure, blur, occlusion, expression |
| Before/after compare slider | FaceApp, Ascension, Symme Studio [S29][S76] | Use for simulations *and* for longitudinal comparisons (with registration, like VISIA) [S41] |
| Selectable reference profiles | MeshScore (age, ethnicity, "look") [S19]; Symme sex-specific ranges [S15] | User-chosen reference population, never silently inferred (see W10) |
| Metric scale from a known quantity | Zenni PD tool [S70]; Dolphin calibration [S43] | Optional calibration (e.g., iris diameter prior, a card, or entered PD) for mm outputs |
| Printed report for consultations | VISIA [S41] | PDF export with a methods appendix and capture metadata |
| "Illustrative only" simulation disclaimer | Crisalix [S42]; QOVES disclaimer [S1] | Watermark simulated images and keep them visually distinct from measurements |
| Granular, per-order consent | QOVES privacy policy [S2] | Aesthetica's equivalent: per-feature, off-by-default network use (ideally none) |

### 5.2 Things to avoid

- Incel-derived tier labels as the default UI ("HTN", "Chadlite", "Chad", "Gigachad") [S76], and "ascend in 30/90 days" countdowns [S8][S76]. If the looksmaxxing tier is required by the product spec, keep it behind an explicit opt-in, use neutral wording, and always pair it with the uncertainty band.
- "You as a 10/10" or "every PSL level" fantasy renders [S5][S76].
- Paywalls after capture, forced App Store ratings, weekly plans, add-on fees [S8][S9][S19][S62][S69].
- Sending faces to third-party LLMs or image generators [S58][S59][S15].
- Physiognomy (personality or wealth from faces) and golden-ratio "ideals" presented as science [S22][S24].
- Per-ethnicity attractiveness rankings [S76].
- Community feeds where minors post faces [S9][S76].
- Surgical or drug suggestions from an AI coach [S10][S61].
- Unverifiable superlatives ("the only accurate …") and inconsistent headline numbers [S1][S14][S76].

---

## 6. Deficiencies Aesthetica should address (prioritized)

Priority: **P0** = a differentiator and must ship in v1; **P1** = strong differentiator, plan for v1 or v1.x; **P2** = important polish.

### P0-1. Per-measurement reliability and uncertainty (addresses W1, W14)
- **Gap:** no consumer competitor shows calibrated uncertainty. Photofeeler (human votes) and Symme (withholding) are the only partial precedents [S51][S15].
- **Design implications:**
  - every measurement carries a value, an uncertainty interval, and a reliability state: *Reliable / Low confidence / Not measurable* plus a reason code (e.g., "head yaw 14° exceeds 8° limit for bizygomatic width");
  - the overall attractiveness estimate shows a range (e.g., "6.1–6.9, 80% interval"), never a bare decimal;
  - in the report, unreliable values are greyed out and excluded from composite scores; the composite shows how many components it used;
  - a "Preliminary" banner (Photofeeler's "Rough") appears when capture quality is low.

### P0-2. Photographic distortion detection and correction: pose, perspective, lens (addresses W3, W4)
- **Gap:** no consumer 2D app detects or corrects camera-distance or focal-length distortion, and pose handling is minimal (Miroir in-plane rotation; Symme withholding) [S25][S15]. Users notice and complain [S7][S21][S26].
- **Design implications:**
  - estimate yaw, pitch and roll and camera distance or field of view (EXIF focal length where present; geometric estimation otherwise);
  - show a **Capture Conditions** card in-app and in the PDF;
  - correct where the correction is validated (in-plane roll; small yaw via 3D model fitting); otherwise flag or withhold the affected metrics;
  - explain *why* in plain language ("Close-up selfies make the nose look larger and the face narrower; this photo was taken from ~30 cm");
  - make this the headline differentiator in positioning.

### P0-3. Repeatability by design (addresses W2)
- **Gap:** competitor scores drift on re-runs, flips and device changes [S5][S7][S10][S21][S23].
- **Design implications:**
  - a deterministic pipeline (same input gives identical output), and mirror-consistency checks (a flipped image must produce the same symmetric metrics, with left and right swapped);
  - **multi-frame aggregation from video or bursts** (no analysis competitor does this, per W16) to report a median and a spread;
  - publish Aesthetica's own test-retest figures in a "Methods & Validation" page in-app (none of the reviewed consumer apps publishes facial-measurement repeatability).

### P0-4. Verifiably local processing (addresses W6)
- **Gap:** the large apps upload faces; one advertises on-device while uploading [S10][S58]; labels can say "Data Not Collected" even with cloud processing [S77].
- **Design implications:**
  - fully offline analysis, simulation and PDF generation;
  - no network calls at all in the analysis path (ideally the app works with networking disabled; consider a visible "Offline" indicator and an inspectable network log);
  - no cloud LLM for narrative text (unlike QOVES, Ascension and PSL) [S1][S58][S59];
  - privacy copy that is literally true and specific ("No photo, landmark or score ever leaves this Mac");
  - local storage with user-controlled deletion and an encrypted library.

### P0-5. Transparent, decomposed scoring (addresses W1, W9, W11)
- **Gap:** overall scores are black boxes, and evidence is cited vaguely ("90+ studies", "human consensus") [S14][S11].
- **Design implications:**
  - show a **contribution breakdown** for the attractiveness estimate (which features moved it up or down, and by how much);
  - separate **measurement** (geometry, objective, with uncertainty) from **aesthetic judgment** (a model estimate of perceived attractiveness with stated training population and limits);
  - cite named sources per norm (as Symme does with Farkas, Ricketts and Goode) [S15] in a methods appendix;
  - never use golden-ratio "ideals" as targets; if shown at all, label them as historical or cultural references;
  - no superlatives ("the only accurate …"), and keep internal numbers consistent everywhere (landmark counts, metric counts).

### P0-6. Ethical monetization (addresses W7)
- **Design implications:**
  - no paywall *after* capture: show what is paid *before* the user captures;
  - no forced rating prompts;
  - prefer a one-time purchase or a transparent license (FaceRate and Milly's lifetime options are the user-approved precedents) [S21][S17];
  - no consumable "scans";
  - no simulated "10/10" upsell.

### P0-7. Name-collision risk
- **Finding:** "Aesthetica: AI Face Analysis" (developer Talip Serhat Kildaci; marketing site aifacerating.com) has been on the US App Store since 2025-06-27 in the same category. Other App Store titles also use the word: "Aesthetica AI", "Aesthetica: AI Photo Curator", and Aesthetica Magazine's app [S67][S35].
- **Implication:** product and legal teams should run a trademark and naming review before branding and App Store submission. This report doesn't assess legal risk.

### P1-1. Real-time capture guidance (addresses W3–W5)
- **Precedents:** only static text ("face the camera at eye level in soft, even light", "Avoid … angled shots") [S37][S38], on-screen guide lines [S24], Symme's guided 3D scan [S15], and clinical headrests and lighting [S41].
- **Design:**
  - a live capture assistant on macOS (webcam or imported video) with pose gauges, distance and FOV estimate, exposure and white-balance check, expression neutrality, and hair or glasses occlusion detection;
  - auto-capture when all checks pass;
  - a guided multi-view sequence (front, ¾, profile) with per-view checklists.

### P1-2. User-controlled reference populations and sex (addresses W10)
- **Design:**
  - the user explicitly selects the sex norms and the reference population for percentiles (MeshScore precedent) [S19];
  - never infer sex silently (Ascension failure) [S61];
  - show the population N and its provenance;
  - no rankings by rater ethnicity (Areum) [S76].

### P1-3. Evidence-graded, non-surgical-first recommendations (addresses W8)
- **Design:**
  - every recommendation is linked to the specific measured finding that triggered it (Symme does this) [S76];
  - each carries an evidence grade, expected visible effect, time horizon and cost;
  - a "What not to change" section, which QOVES users praise [S1];
  - no drug, supplement or surgical directives; at most "discuss with a licensed clinician" (QOVES disclaimer) [S1];
  - popular looksmaxxing practices that competitors push (e.g., "Mewing drills", "Chin tucks", resistance chewing) [S9][S12][S76] shown only with the evidence grade from the science team's review, never as presumed-effective routines.

### P1-4. Identity-preserving, local appearance simulation (addresses W13)
- **Design:**
  - parametric or local edits for hair, facial hair and glasses that don't regenerate the whole face (the KBMSoft "does not distort your face" praise) [S31];
  - 3D-aware glasses placement with real frame dimensions (Warby Parker and Zenni precedents) [S72][S70];
  - combining hair + beard + glasses in one render (Glowify gap) [S34];
  - a before/after slider [S29];
  - watermark "Simulation – illustrative only" (Crisalix) [S42];
  - an identity-similarity check that blocks outputs that drift too far (QOVES names "identity loss" as a known failure) [S1].

### P1-5. Wellbeing safeguards (addresses W12)
- **Design:**
  - 18+ gating; no social feed;
  - a neutral default tone;
  - the "looksmaxxing tier" is opt-in, uses neutral labels by default, and always shows the uncertainty band;
  - resource links;
  - copy that frames outputs as *photo-conditioned estimates* (Photofeeler: impressions, not the person) [S50];
  - a reminder that percentiles depend on the reference population.
- **Why:** this is a positioning advantage given the press environment [S54][S55].

### P2-1. Professional-grade PDF report (addresses W15)
- **Precedents:** VISIA printed reports; the QOVES report structure [S41][S1].
- **Design:** see §7. Include capture metadata, quality, per-feature reliability and a methods appendix, so a user can bring it to a clinician.

### P2-2. Registered longitudinal comparison
- **Precedents:** VISIA slider and side-by-side; QOVES multi-year tracking; competitor progress photos [S41][S1][S8].
- **Design:** align sessions by landmarks before comparing. Show change only when it exceeds measurement uncertainty ("change within noise" otherwise). No competitor does this.

### P2-3. Profile and multi-view fusion
- **Gap:** Milly and MeshScore are front-only [S17][S19]; profile analysis exists only in cloud apps or 3D-scanner apps.
- **Design:** fuse front, ¾ and profile into one report, with view-specific metrics clearly attributed to their source view.

### P2-4. Licensing hygiene for the engine
- OpenFace is noncommercial-research-only [S45], and Face++ and Perfect Corp are cloud APIs [S46][S36]. The engine team should prefer permissively licensed, locally runnable models. Team 2/engine should verify the licences of every model and dataset used.

---

## 7. Suggested report structure for Aesthetica (synthesized from best competitor patterns)

1. **Cover.** Date, photo thumbnails, capture conditions summary (pose, distance or FOV, lighting) and overall reliability grade ("Preliminary" banner if low). *Origin: VISIA printed report; Photofeeler "Rough"* [S41][S51].
2. **Summary.**
   - Attractiveness estimate with an interval and a contribution breakdown.
   - Optional tier, opt-in and neutral.
   - Top 3 strengths and top 3 opportunities, each linked to measurements.
   - *Origin: PSL ranked list; Ascension "what's holding you back"* [S9][S76].
3. **Capture Quality and Distortion.**
   - Detected yaw, pitch and roll, estimated camera distance and focal length, lens-distortion impact on key ratios (with before/after correction values), lighting and blur.
   - **Unique to Aesthetica (no competitor equivalent found).**
4. **Measurements by region** (Proportions/thirds, Eyes & brows, Nose, Lips & chin, Jaw & neck, Profile, Symmetry, Skin).
   - Each row: value ± uncertainty, reference range (named population and source), slider, reliability state, "how measured" replay, and "changeable?" flag.
   - *Origin: Symme, Milly, Ascension* [S15][S17][S76].
5. **Strengths and weaknesses narrative.** Template-generated locally. *Origin: QOVES "Closing Notes"* [S1].
6. **Recommendations.** Habits vs one-time changes, evidence grade, expected impact, horizon, and a "What not to change" section. *Origin: Ascension, QOVES* [S76][S1].
7. **Simulations.** Hair, facial hair and glasses, marked "illustrative", each with an identity-similarity score. *Origin: Crisalix disclaimer; Warby Parker sizing* [S42][S72].
8. **Progress** (if prior sessions exist). Registered comparison; only changes beyond noise are highlighted. *Origin: VISIA, QOVES* [S41][S1].
9. **Methods and limitations appendix.** Models and versions, norms and citations, validation and test-retest figures, privacy statement ("processed entirely on this Mac").

---

## 8. Open items and verification gaps

- **Exact current prices** for QOVES, Umax, UCHAD, PSL, Ascension and Symme couldn't be read from public pages. A teammate with a sandbox Apple ID could read the paywall screens without purchasing. Note that this requires installing apps, and possibly an account, which this team's rules excluded.
- **Reddit sentiment** (r/looksmaxing, r/QOVESStudio) couldn't be accessed. Consider a manual read by a human teammate [S75].
- **Paid report interiors** (QOVES, Ascension, Symme) are known only from marketing material.
- **3Shape OrthoAnalyzer's facial-photo features** and **Betaface** capabilities remain unverified [S47].
- **The Google Play UCHAD listing names developer "Mavtao", while iOS names Promi LLC** [S8][S62]. Ownership is unclear.
- **Many "Umax"-named clones exist from different developers** (e.g., "UMAX AI: Face Harmony, Looksmax" by Toon Tech Ltd, whose Data safety section says "Data isn’t encrypted") [S74]. Brand confusion is endemic in this category.
