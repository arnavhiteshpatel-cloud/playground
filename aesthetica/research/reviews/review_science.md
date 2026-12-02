# Independent review of the Team 2 science evidence base

**Reviewer:** independent science reviewer (adversarial review) · **Date:** 2026-12-02
**Files reviewed:** `research/science/REPORT.md`, `evidence.yaml`, `feature_priors.yaml`, `sources.json`, `_notes.md`.
**Cross-checked against:** `research/community/REPORT.md` §0.7 and §6, `research/anatomy/REPORT.md`, and the evidence fields in `registry/measurements.yaml`.
**Companion files:**
- `citation_audit_science.csv`: 150 audited claims.
- `proposed_measurement_evidence_grades.yaml`: proposed grades for the 57 `to_be_reviewed` registry fields.

---

## 1. Bottom line

1. **The literature summary is mostly accurate.** Of 150 audited claims:
   - 130 verified (86.7 %);
   - 12 misquoted (8.0 %);
   - 6 not supported by the cited source, or contradicted by omitted evidence (4.0 %);
   - 2 inaccessible to the reviewer too (1.3 %).

   The Rhodes 2006 meta-analytic values, the Kleisner 2023 and Lee 2025 estimates, and the Holzleitner, Germine, Hehman and Kramer agreement figures are reproduced exactly. The DOI audit passed:
   - All 144 DOIs resolve on Crossref to the right title and first author.
   - The 2 missing DOIs have been added.
   - Year mismatches are only online-versus-issue dates.

2. **The errors cluster in a few places, and the conclusions drawn from them matter more than the arithmetic.**
   - **Foo 2017.** Every Foo 2017 coefficient was a *partial* correlation reported as a zero-order r. This produced a phantom "discrepancy" with de Jager 2018 and under-reported female femininity (.87, not .72) and female adiposity (−.58, not −.35). Corrected.
   - **Close-range photos.** The report said close-range or wide-angle photos *widen* the face. The cited study (Třebický 2016) and Team 3's own measurements show the opposite: fWHR goes down. Corrected.
   - **The "honest ceiling".** The ceiling of r ≈ .55–.75 on how well any model can predict one person's ratings rests on a consensus share *c* that mixes incompatible quantities. One of its supports (Kramer 2018) actually shows shared taste exceeding private taste. A SCUT-FBP5500 table was misread as panel-level agreement. The ceiling is arithmetically right but depends on the face set; it is not a universal constant.
   - **Tier-A magnitudes.** The magnitudes behind the "Tier A" families mostly come from *rated* traits and *manipulated* stimuli. The engine will *measure* traits from photographs, and for that the expected effects are much smaller. Counter-evidence was left out:
     - measured averageness has meta-analytic r .09 (N = 5 studies);
     - Holzleitner 2019 ranked averageness and dimorphism among the weakest predictors;
     - Fiala 2021 (5 populations) found morphological averageness and dimorphism "not good predictors".
   - **Canthal tilt.** The verdict "weak and ethnicity-reversed" rests on 7 composite faces. It ignores a 3,517-face study whose human-rating sensitivity analysis agreed, and an unreviewed 3D study of 325 Italians. Both point to a *positive* association.
   - **Adiposity.** The report recommends scoring adiposity as a Tier-A family with a female optimum of BMI ≈ 18–20. That straddles the WHO underweight threshold, and it comes from small student samples doing interactive transform tasks. This is the one recommendation that could directly harm users.

3. **The registry deliverable was not done.** Team 2 graded none of the 57 `to_be_reviewed` registry fields; its files never mention the registry.
   - 18 of the 57 measurements have no coverage at all in `feature_priors.yaml` or `evidence.yaml`.
   - 13 are covered only by global symmetry evidence.
   - Proposed grades are in the companion YAML: 34 × class 1, 11 × class 2, 9 × class 3, 2 × class 4, 1 × class 5.
   - None of the 11 class-2 measurements should be scored on its own.

---

## 2. Method

- **Citation audit.**
  - Full texts were re-obtained independently for 23 papers. Among them:
    - Rhodes 2006 (author-hosted copy);
    - Foo 2017, Germine 2015, Kramer 2018, Coetzee 2014, de Jager 2018, Jones & Kramer 2016, Geniole 2015, Bryan 2012, Nakamura 2019, Popenko 2017, Peterson 2022, Zhan 2021, Mogilski 2018, Pallett 2010, Jones 2018, Burke & Sulikowski 2010, Lee 2025 (all via PMC);
    - Holzleitner 2019 (OSF preprint);
    - Kleisner 2023 (Stirling accepted manuscript);
    - Hehman 2017 (author PDF);
    - Jones & Jaeger 2019 (MDPI);
    - SCUT-FBP5500 (arXiv).
  - Abstracts for all other sources came from Europe PMC, PubMed, OpenAlex and Semantic Scholar.
  - All 146 DOIs were checked against Crossref.
  - The team's `_cache` was **not** used as evidence.
- **Logic audit.** Rated vs measured traits, manipulated vs natural stimuli, WEIRD samples, causal language, measurability from photos, double counting, sex-specific claims, and evidence-class assignment.
- **Counter-evidence search.** Targeted searches on:
  - symmetry independent of averageness;
  - predictors of male attractiveness;
  - cross-cultural failures;
  - canthal tilt;
  - and, for registry grading, periorbital darkness, cervicomental angle, ear protrusion, nasolabial angle, buccal corridor, and attractive-versus-normal anthropometry.

---

## 3. Findings

Severity:
- **critical** — would make the methodology invalid or harmful if adopted;
- **major** — materially changes a number, a tier, a class or a design decision;
- **minor** — accuracy or transparency.

"Fixed" means corrected in the science files (logged in §4). "Rec." means a judgement call left to Team 2 or the methodology team.

| # | Severity | Finding | Evidence | Required action |
|---|---|---|---|---|
| F1 | **critical** (ethics + validity) | **Adiposity is a Tier-A "score" family with an optimum of BMI ≈ 18–20 for female faces** (REPORT §6.1, §17.1, §17.5; `feature_priors.adiposity`). (a) That optimum straddles the WHO underweight cut-off (18.5). (b) It comes from interactive transform tasks with n = 20–96, mostly Caucasian students. (c) Coetzee 2011 shows women choose *less* adiposity for attractiveness than for health, a cultural thin ideal. Rural and low-media groups prefer more adiposity in female faces (d .69–.97). (d) The headline r −.13 to −.59 mostly comes from *rated* adiposity. Measured BMI gives b −.18 for women, is null in African samples, and is positive for Namibian men (Kleisner 2023). The engine would use 2D proxies with even weaker validity: perceived adiposity–BMI r .71; fWHR–BMI r .31. Community data show minors use these apps. | de Jager 2018 Table 1 (FT); Coetzee 2011 (ABS); Kleisner 2023 (FT); Geniole 2015 (FT); community REPORT §0.8 | Rec. Do not score adiposity as a primary family. If it is used at all: never reward any value below the population health optimum; make it population-specific; never apply it to under-18s; never present it as advice. Otherwise report it descriptively. The methodology team must decide; the default should be "describe". |
| F2 | major | **Foo 2017 coefficients were misquoted.** Table 3's "r" is a partial correlation computed from t (age plus the other rated traits controlled), but it was reported and used as a zero-order r. Zero-order (Table 1): women femininity **.87** (not .72), adiposity **−.58** (not −.35; this was the "discrepancy" with de Jager), symmetry **.57** (not .17); men masculinity **.30** (not .41); men yellowness .23 (p = .02) and lightness −.28 (p = .01). SYM-03 also cites Foo as support for "symmetry overstated", but in Foo symmetry was an *independent* predictor for men (β .30). | Foo 2017 Tables 1, 3 (FT); r = t/√(t²+df) reproduces Table 3 exactly | **Fixed** in REPORT §5.1, §5.2, §6.1, §7, and in evidence DIM-01/02, ADI-01, SKN-02, feature_priors, sources, _notes. Rec.: remove `foo2017` from SYM-03 or reword it. |
| F3 | major | **Tier-A magnitudes are not the magnitudes the engine will see.** The engine *measures* traits from photos. (1) The averageness headline r ≈ .37–.40 is dominated by *rated* averageness (22 of the 27 real-face samples); *measured* averageness gives r .09 (N = 5). (2) In the largest measured-shape female sample (Holzleitner 2019, n = 594), image sparseness > BMI > dimorphism > averageness > asymmetry, which the authors say fits other work suggesting averageness and dimorphism are "relatively unimportant for women's facial attractiveness". Omitted. (3) Fiala et al. 2021 (5 populations, same lab as Kleisner) found "morphological averageness and sexual dimorphism are not good predictors of perceived attractiveness". Omitted; it contradicts "in every population sampled". (4) Lee 2025 measured effect sizes, never quoted: distinctiveness −0.26 points per SD on a 7-point scale, about half the female femininity effect (0.54). | Rhodes 2006 p.204 (FT); Holzleitner preprint Discussion (FT); Fiala 2021 doi:10.1017/ehs.2021.33 (ABS); Lee 2025 (FT) | Rec. In §0, §3 and §17.1, report measured-trait effects next to rated ones. Downgrade averageness from "most consistent" to "most consistent in some multi-population GM studies; null in others". Treat Tier-A magnitudes as upper bounds and expect small per-SD effects for landmark metrics. |
| F4 | major | **The inter-rater ceiling (§0.1, §17.3, App. A) is presented as universal but depends on the face set.** (a) The *c* bracket mixes different quantities: Holzleitner's ICC .30 and Hehman's .36 include within-rater noise, but Germine's 48 % is computed *after* removing self-inconsistency, so it overstates *c* on the scale used. (b) §0.1 says "stable personal taste is about as large as shared taste", citing Kramer 2018, among others. Kramer found the opposite: beholder index .31, i.e. 69 % of stable variance shared, "less so by the latter". Bronstad (.41) and Leder (.36–.40) also show shared > private. (c) The SCUT-FBP5500 ".74–.80 male vs female" figures are not panel-mean correlations (see F5). If they are individual-level, SCUT's *c* is ≈ .6–.8, well above .30–.50. Agreement rises with face-set heterogeneity (age, ethnicity), as Kramer notes. A within-age, within-sex percentile display would sit at the low end; a mixed-age set would sit higher. | Germine 2015 (FT); Kramer 2018 Table 1 and Discussion (FT); Holzleitner (FT); Hehman (FT); Liang 2018 Table III (FT) | Rec. Re-word: "a perfect consensus predictor would correlate ≈ .55–.75 with a single new rater **for homogeneous young-adult face sets**; higher for heterogeneous sets". Re-estimate *c* on the actual reference ratings with repeated-rating variance-component models before setting any interval width. Drop Kramer from the "≈ equal" sentence. |
| F5 | major | **A SCUT-FBP5500 table was misread.** AGREE-01 and §2.1 treat Table III (.743–.800) as agreement between male and female *panel means*. The table has three columns per subset (female, male, all labelers). Two 30-rater means with per-face SD .6–.7 would correlate > .9, so these must be individual-level correlations. The paper also says the labelers were Asian (the team wrote "nationality not stated"), and the faces are aged **15–60** (minors included). | Liang 2018 §III.A–C (FT) | Nationality and face ages **fixed** (evidence MODEL-01, _notes). Rec. Remove SCUT from the group-mean agreement list. Feed its implied *c* into F4. Flag the under-18 faces to Team 15. |
| F6 | major | **Canthal tilt evidence is weighted the wrong way round.** "Ethnicity-reversed" rests on Rhee 2012 (7 composites). Wang 2026 (3,517 East-Asian faces) found larger tilt with higher scores, and its abstract says human-rating and age-adjusted sensitivity analyses "generally supported" this; the report said only "the outcome is a model's output". Sforza et al. 2015 (3D anthropometry, 126 attractive vs 199 normal Italians) found *increased* eye-fissure inclination in attractive men and women. It was not reviewed. Bashour & Geist (93 %) is a manipulation of *medial* canthal tilt in female faces. All non-composite evidence points the same way. Confounders: age (lid laxity), eye opening, femininity, head pitch. | Wang 2026 (ABS); Sforza 2015 doi:10.2319/012814-75.1 (ABS); Rhee 2012 (ABS); Bashour 2007 (ABS) | Wang sentence **fixed**. Rec. Re-grade EYE-02 as two claims: "positive canthal tilt is associated with attractiveness" = class 2, weak, low certainty, confounded; "a fixed or universal ideal tilt" = class 4/5. Engine: describe, population-referenced, pitch-gated, never a target. Align the registry (currently class 3) and the community grade. |
| F7 | major | **Close-range distortion was stated in the wrong direction.** REPORT §6.1 said "wide-angle, close-range capture widens and rounds the lower face", and `feature_priors.adiposity` said "wide-angle widens face". Třebický 2016: shorter focal length gives a *smaller* fWHR. Team 3 measured fWHR −0.27 and facial index +9.9 going from 3 m to 0.3 m. The community also reports "face slimmer, nose bigger". This matters for any distance correction of the adiposity proxies. | Třebický 2016 (ABS); Ward 2018 (ABS); `research/anatomy/REPORT.md` §6 | **Fixed** in REPORT §6.1 and feature_priors. |
| F8 | major | **Symmetry is over-generalised and cited selectively.** §0.6 says symmetry "disappears once averageness is controlled". Rhodes, Sumich & Byatt 1999 found "symmetry and averageness made independent contributions", and Rhodes 2006 repeats this. The report cites that paper only for the converse. Also omitted: Jones & Jaeger 2019 2AFC, symmetrised faces chosen 53 % (d .30, p = .002); colour/texture symmetry was an informative random-forest feature (.15); Komori 2009, symmetry equal to averageness in male faces; Foo 2017, symmetry an independent predictor for men (rated). Van Dongen 2011 meta-analysed *fluctuating asymmetry* including body traits, so applying its 30–50 % correction to Rhodes' facial r .25 is an extrapolation. | Rhodes 1999 (ABS); Rhodes 2006 p.206 (FT); Jones & Jaeger (FT); Komori (ABS); Van Dongen (ABS) | Rec. Re-word as: weak; no independent effect in natural-variation GM studies; small independent effects in manipulation and some regression studies. The engine decision ("describe, flag gross asymmetry") stands. |
| F9 | major | **Youthfulness magnitude is a category error.** `feature_priors.youthfulness_cues.magnitude` and §17.1 give "target 31.6 % of rating variance (Hehman 2017)" as the effect of youthfulness. A target-ICC is the share of rating variance due to faces on a combined *youthful + attractive* composite, not an effect size. It also comes from Analysis 3 (50 Chicago Face Database faces, 211 MTurk raters), not from the 3,069-face / 6,985-rater analysis credited in YOUTH-01. | Hehman 2017 Analysis 3 (FT) | Sample sizes **fixed** in YOUTH-01 and sources. Rec. Replace the magnitude with "no effect size; direction supported (Kwart 2012; Kleisner 2023 age decline in female faces)". |
| F10 | major | **Double counting across feature families is not controlled.** Many registry metrics are proxies of the Tier-A families, and the registry's per-measurement `redundancy_group`s do not span families: for example `fwhr` (`face_shape_aspect`) and `bigonial_bizygomatic_ratio` (`jaw_width_relative`) are both adiposity proxies. Groupings: (a) fWHR, facial index, bigonial/bizygomatic, cervicomental → adiposity; (b) lip fullness, eye size, nose size, chin/jaw, brow position → dimorphism; (c) skin evenness, texture, periorbital, lip height → youth. | Coetzee 2010; Geniole 2015; Rhodes 2006 (Johnston & Franklin); Gunn 2009 | Rec. Add a family-level redundancy map so that no proxy is scored alongside its family; the proposed grades mark each case. |
| F11 | major | **The 57 registry fields were not graded, and literature for them is missing.** Team 2 never mentions the registry. Uncovered measurements include periorbital darkness, cervicomental angle, ear protrusion, nasolabial/upper-lip inclination, and forehead and face-width ratios. Studies the reviewer found that were not reviewed: the Sforza/Ferrario attractive-versus-normal 3D anthropometry series; Naini 2015 (upper-lip inclination) and 2016 (submental-cervical angle) silhouette studies; Jones et al. 2016 (periorbital luminance and perceived health); Fink 2025 (under-eye skin, 5 ethnic groups); Pausch 2020 (ear protrusion). | `registry/measurements.yaml`; sources listed in the proposal | Proposal written (`proposed_measurement_evidence_grades.yaml`). Rec. Team 2 to confirm, then Team 3 to apply. |
| F12 | major | **Male faces are under-supported, and some conclusions rest on synthetic faces.** §0.8 says geometric models "explain almost none [of the variance] for male faces (Said & Todorov 2011)"; that comes from synthetic FaceGen faces. In real faces, measured distinctiveness predicts male attractiveness (Kleisner 2023; Lee 2025; Komori 2009). Skin colour predicts male attractiveness in natural faces (Scott et al. 2010; Stephen 2012, title only; Torrance 2014 surface > shape for men). The latter contradicts "skin colour weak in natural variation". | Holzleitner p.4 (secondary on S&T); Scott 2010 doi:10.1371/journal.pone.0013585 (ABS); Torrance 2014 (ABS) | Rec. Qualify §0.8 and MODEL-02. State that the expected male signal is small shape plus surface/colour. The ethical exclusion of skin tone is unaffected. |
| F13 | minor | **"Out-of-sample R² can fall to ≈ 0"** (§1, §8) is generalised from a 109-face random forest. In 594 faces, the combined top-down model's 10×10 cross-validated RMSE (.47) matched the face-space model's (.46), so it did not collapse. | Jones & Jaeger (FT); Holzleitner (FT) | Rec. Qualify: "with small samples". |
| F14 | minor | **Photo effects are overstated in the summary.** "Photo conditions change judgments as much as faces do" (§0.9) generalises from *ambient* internet photos (Jenkins 2011). Controlled distance effects are small: Bryan 2012 d ≈ .23–.31. Expression variance is below identity variance (Morrison 2013). | Bryan (FT); Jones & Jaeger (secondary on Morrison) | Rec. Qualify. Capture gating remains justified. |
| F15 | minor | **Skin-lightness evidence is under-reported.** Black South African raters preferred *lighter*, yellower, redder complexions in African faces (Coetzee 2014). The report says only that they relied on colour cues. Transparency matters here because this is exactly why scoring tone would encode colourism. | Coetzee 2014 (FT) | Rec. State the direction. Keep the exclusion. |
| F16 | minor | **Evidence-class taxonomy is misused.** The five classes describe face features. AGREE-01, PHOTO-01..03, SCALE-01, MODEL-01 and HOL-01 are methodological findings labelled "(2) attractiveness association", which inflates the count of supported associations (37). Class and status contradict each other in places: DENT-03 is "class 4, supported"; EYE-02 is "class 4, disputed". SKN-05 is class 2 although attractiveness was not rated. PROP-02 (canons) is class 4 but the registry has the thirds metrics at class 5. | `evidence.yaml` | Rec. Add a "methodological" class or flag. Harmonise canons ("canons as ideals" = class 5) with the registry. |
| F17 | minor | **Fixed metadata and wording errors.** Germine 2015 population "US online" → Australian Twin Registry, mean age ~45. Alam 2015 measured *self*-evaluation, not attractiveness. Jones & Kramer gain correlations −.53/−.48 are Study 1 only; Study 2 is −.40/−.42. Geniole: 95 % CI −.40 to −.10, significant heterogeneity, and a manipulated-fWHR null (d .06). Kleisner 2023 is EHB 45(1):82–90 (2024 issue). Missing DOIs for Burke & Sulikowski and SCUT-FBP5500. | Sources as listed | **Fixed** (§4). |
| F18 | minor | **The "fWHR −.26 (via adiposity)" claim** (§17.1) is an inference; Geniole did not test mediation. | Geniole 2015 (FT) | Rec. Label it as an inference. |
| F19 | minor | **Omitted findings in sources the team cites.** Dixson 2018 found an overall 2AFC preference for bearded faces (HAIR-01 cites it only for "no cycle effect"). Jones, Schild & Jones found White/East-Asian landmark differences "small, easily corrected". | Abstracts | Rec. Add both. |
| F20 | minor | **SCUT's "geometric" baseline is an 18-dimensional ratio vector with shallow regressors.** So "geometry r .59–.73 vs CNN .90" overstates the geometry-versus-appearance gap. | Liang 2018 §IV (FT) | Rec. Qualify. |
| F21 | minor | **Cross-team inconsistencies.** (a) Gonial angle: science says "none located"; Team 1 uses Mommaerts & Cleymaet 2023 (online consensus survey: 125.5°, ratio .83; weak design, no effect sizes). (b) Team 1 §6 grades fWHR "(2) for short-term attractiveness" from one speed-dating study; the meta-analysis, which included short-term desirability, is negative. (c) Team 1 §6 grades midface ratio "(2) average is best", but Pallett tested two different ratios, so this is an extrapolation. (d) Duplicate ids for the same paper: `rhee2012` vs `rhee_2012_eyes`; `popenko2017` vs `popenko_2017`. (e) Registry `canthal_tilt_deg` is class 3 while EYE-02 is class 4. | community REPORT §0.7, §6; registry | Rec. Harmonise as in the proposal. Community fWHR (2) → small negative, class 2; "high fWHR attractive" class 5; midface-ratio ideal class 4. |
| F22 | minor | **`_notes.md` labels Rhodes 2006 inconsistently**: "[ABS; numbers via secondary sources]" at l.22 and "[FT]" at l.100. The FT values are correct. | `_notes.md` | Rec. Delete the stale l.22 entry. |

**What holds up well.** The following were verified and are well argued:
- golden ratio and neoclassical canons not supported (all 9 sources checked);
- male masculinity method-dependent;
- female femininity robust;
- holism and feature interactions;
- photo-capture factors;
- makeup effect sizes;
- profile and dental tolerance bands;
- "describe, don't score" for brows, lip ratios, iris colour and buccal corridors;
- the exclusion of skin tone, iris colour and health inference.

---

## 4. Edits applied to `research/science/` (objective errors only)

All edits are marked in place. Pre-edit copies of `evidence.yaml`, `feature_priors.yaml`, `sources.json` and `_notes.md` were kept outside the project during the review. `REPORT.md`'s pre-edit wording is given verbatim in the table below.

| # | File / location | Before | After | Evidence |
|---|---|---|---|---|
| E1 | REPORT §5.1 | "rated femininity: r = .72, β = .70" | "zero-order r = .87; partial r = .72 (β = .70) controlling age, averageness, symmetry and adiposity … [Corrected …]" | Foo Tables 1, 3 |
| E2 | REPORT §5.2 table | "Rated masculinity, Foo 2017 \| r = .41" | "zero-order r = .30; partial r = .41 (β = .35) …" | Foo Tables 1, 3 |
| E3 | REPORT §6.1 | "Foo 2017 reports r −.50 (men) and −.35 (women) in its regression table; de Jager lists −.58 for Foo's women, a discrepancy noted." | "zero-order r −.50 (men) and −.58 (women) … the −.50/−.35 are partial correlations … no discrepancy" | Foo Table 1; de Jager Table 1 |
| E4 | REPORT §6.1 | "Wide-angle, close-range capture widens and rounds the lower face." | Close range gives a *smaller* fWHR (narrower outline) and a larger nose (Třebický 2016; Ward 2018) | Třebický 2016 abstract; Team 3 §6 |
| E5 | REPORT §7 | "yellowness r .18 (men, p = .07), .10 (women)" | partial-r label, plus zero-order men yellowness .23 (p = .02), lightness −.28 (p = .01) | Foo Tables 1, 3 |
| E6 | REPORT §7 | "(r −.53/−.48)" | "… in Study 1; −.40/−.42 in Study 2" | Jones & Kramer 2016 |
| E7 | REPORT §8 | "no association with appearance evaluation" | "no association with the students' *self-evaluation* …; attractiveness was not rated by others" | Alam 2015 abstract |
| E8 | REPORT §9.1 | "The outcome is a model's output" | adds: human-rating and age-adjusted sensitivity analyses "generally supported" the pattern | Wang 2026 abstract |
| E9–E12 | evidence DIM-01, DIM-02, ADI-01, SKN-02 | Foo partial r presented as r | zero-order and partial both given | Foo Tables 1, 3 |
| E13 | evidence AGREE-03 | "population: US online"; "547 MZ + 214 DZ pairs" | Australian Twin Registry, mean age ~45, tested online; "+660 singletons" | Germine 2015 Methods |
| E14 | evidence YOUTH-01 | "n_stimuli: 3,069 faces …; n_raters: 6,985" | variance components from Analysis 3: 50 Chicago Face Database faces, 211 raters (Analysis 2 Ns kept for dimension structure) | Hehman 2017 Analysis 3 |
| E15 | evidence MODEL-01 | "(rater nationality not stated in text read)" | "faces aged 15–60 …; referred to in the paper as Asian labelers (Sec. III.C)" | Liang 2018 |
| E16 | evidence COS-01 | "r −.53 …, −.48" | adds Study 2 −.40/−.42 | Jones & Kramer 2016 |
| E17 | evidence PROP-01 | "no association (Alam 2015)" | "no association with self-rated appearance (…attractiveness not rated by others)" | Alam 2015 |
| E18–E19 | evidence FWHR-01 | "ci_or_se: n faces 721 / observers 335"; "moderate heterogeneity not verified here" | 95 % CI −.40 to −.10, k = 14, 659 of 721 faces male; Q13 = 50.69, p < .0001; manipulated fWHR d = .06 | Geniole 2015 |
| E20 | evidence EYE-02 | Wang note: AI-score only | adds the human-rating sensitivity sentence | Wang 2026 |
| E21 | feature_priors.dimorphism.magnitude | "Foo 2017 rated r .72" | "zero-order r .87 (partial r .72)" | Foo |
| E22 | feature_priors.adiposity.magnitude | "Foo 2017 men −.50, women −.35" | "mostly RATED adiposity … zero-order men −.50, women −.58; partial −.50/−.35" | Foo |
| E23 | feature_priors.adiposity.photo_requirements | "(wide-angle widens face)" | close range gives a SMALLER fWHR (narrower outline) and a larger nose | Třebický; Ward |
| E24 | feature_priors.skin_colour.magnitude | "yellowness r .18 (men, ns), .10 (women)" | partial-r label, plus zero-order men yellowness .23, lightness −.28 | Foo |
| E25 | sources.json foo2017.notes | partial r listed as r | zero-order and partial both listed | Foo |
| E26 | sources.json kleisner2023.venue | "Evolution and Human Behavior (online 2023)" | "… 45(1):82-90 (issue 2024; online 2023)" | Crossref |
| E27 | sources.json germine2015.n | "547 MZ + 214 DZ twin pairs; 200 faces" | adds Australian Twin Registry, 660 singletons, tested online | Germine |
| E28 | sources.json hehman2017.notes | — | adds "(Analysis 3: 211 MTurk raters, 50 Chicago Face Database faces)" | Hehman |
| E29 | sources.json burke_sulikowski2010.doi | null | 10.1177/147470491000800404 | Crossref |
| E30 | sources.json liang2018.doi | null | 10.1109/ICPR.2018.8546038 | Crossref |
| E31–E34 | _notes.md: Foo Table 3 label, de Jager "discrepancy", Germine population, SCUT labelers | as above | corrected with "[review …]" tags | as above |

Not edited because they are judgement calls: everything marked "Rec." in §3. The in-text year "Kleisner 2023" was kept; only the venue was updated. No ids were changed, so `evidence.yaml`, `feature_priors.yaml` and the REPORT still resolve (re-checked: 0 unresolved ids; YAML and JSON parse).

---

## 5. Registry: proposed evidence grades (summary)

Full detail is in `proposed_measurement_evidence_grades.yaml`. It uses only sources whose abstract or full text the reviewer read: 8 new sources, listed with DOIs and not yet added to `sources.json`.

| Class | n | Measurements |
|---|---|---|
| 1 measurable, no validated association | 34 | 13 asymmetry metrics (global symmetry evidence only); facial index; lower-face, nasal-height and chin-height proportions; forehead, bitemporal and face-width-level ratios; interbrow; scleral show; nasal index; nose/mouth width; nasofrontal; cupid's bow; commissure tilt; philtrum/vermilion; chin width and contour; mentolabial; bigonial/bizygomatic (an adiposity proxy, not to be scored separately); ear protrusion (pilot only); smile width |
| 2 supported (all weak/low or moderate) | 11 | fWHR (small negative); brow-to-lid distance; nasolabial angle and nasal tip projection (single-model tolerance bands); lip fullness (female); facial convexity; cervicomental angle; gingival display (lay threshold ~4 mm); skin texture; skin-tone evenness; periorbital darkness (health perception) |
| 3 variable preference | 9 | brow slope, apex and thickness; eye aspect ratio; intercanthal index (contradictory directions); E-line upper and lower; hair-forehead coverage; facial hair |
| 4 convention | 2 | nasomental and nasofacial angles |
| 5 contradicted | 1 | buccal corridor ratio |

None of the 11 class-2 measurements justifies standalone scoring. Skin texture and skin-tone evenness could feed one gated, age-referenced skin family. Lip fullness could be at most a weak female term inside the femininity family.

---

## 6. Implications for the methodology team

1. **Use the science as direction and shape, not as weights.** All Tier-A magnitudes are upper bounds from rated or manipulated traits. For landmark metrics measured from photos, expect small per-SD effects:
   - Lee 2025: distinctiveness ≈ −0.26 points per SD on a 7-point scale; female femininity ≈ 0.54;
   - male masculinity ≈ 0;
   - measured BMI b ≈ −.18 (women).

   Fit coefficients on licensed rated data. Do not transcribe them from the literature.
2. **Adiposity should be "describe" by default (F1).** Never let any score reward underweight-adjacent faces, and never score minors.
3. **Uncertainty: the individual-rater band must be estimated, not quoted (F4).** Collect repeated ratings on the reference set and fit target, perceiver, P×T and residual components. Report the ceiling for the actual display population: within-sex, within-age-band percentiles will sit near *c* ≈ .3–.4, while mixed sets sit higher.
4. **Canthal tilt (F6) and symmetry (F8): describe only.** Canthal tilt has a weak positive association with real confounders and no fixed ideal. Symmetry: flag only gross asymmetry.
5. **Prevent double counting (F10).** Use a family-level redundancy map in which a proxy never adds to its family.
6. **Lower expectations for the transparent male model (F12)**, and include surface information in any male model.
7. **Registry.** Adopt or adjust the proposed grades. Keep every measurement except shape typicality descriptive until it has been validated on rated data.

---

## 7. Limitations of this review

- About 60 % of the sources were audited at abstract level only, the same limit Team 2 had. Hönekopp 2006, Dixson & Brooks 2013 and Stephen 2012 full texts were inaccessible.
- The SCUT Table III interpretation (F5) is an inference from the table structure and arithmetic. The paper's wording is ambiguous.
- The Kleisner 2023 distinctiveness slope magnitude is only in its supplement, which was not obtained.
- The counter-evidence searches were targeted, not systematic.
