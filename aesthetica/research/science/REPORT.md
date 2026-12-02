# Aesthetica — Scientific evidence review: what the peer-reviewed literature says about facial attractiveness

**Team 2 (Scientific Research) · compiled 2026-12-02 · status: complete first edition**

Companion files (same directory):
- `evidence.yaml` — 63 machine-readable findings with evidence class, effect sizes, study details, photo applicability, status.
- `sources.json` — 146 sources with DOI/URL, design, sample, and whether the full text was read.
- `feature_priors.yaml` — per-feature-family guidance (direction, nonlinearity, magnitude, sex dependence, score vs describe).
- `_notes.md` — raw extraction log (numbers with where they came from); `_cache/abstracts.jsonl` — API-retrieved abstracts/metadata used (full texts were read but not stored in the project tree).

---

## 0. Executive summary

1. **"Attractiveness" has two layers.** The *mean* rating of a panel is highly reliable and agreed across rater sex (r ≈ .87–.99 between male and female panels) and fairly well across cultures (group-mean r ≈ .5–.94, lower for unfamiliar ethnicities). An *individual* rater, however, shares only about **30–36 %** of their rating variance with that consensus. Stable personal taste is about as large as shared taste (Hönekopp 2006; Germine 2015; Hehman 2017; Holzleitner 2019; Kramer 2018). **A perfect predictor of consensus would correlate only ≈ .55–.75 with any single new person's ratings.** This is the honest ceiling for any "your attractiveness is X/10" claim.
2. **The most consistent face-shape predictor is averageness/typicality** — being close to the population mean shape (meta-analytic r ≈ .37–.40 in real faces; Rhodes 2006). Recent multi-country geometric-morphometric studies (Kleisner 2023, 10 countries; Lee 2025) find it in both sexes and every population sampled. But the average is not the optimum: attractive faces also deviate in sex-typical and youthful directions.
3. **Femininity in women's faces is reliably attractive** (meta r .64 for rated femininity; measured-shape b ≈ .24 standardized, consistent across 10 countries; preferred in all 28 countries in Marcinkowska 2014). **Masculinity in men's faces is not.** Its sign depends on method: rated masculinity is positive (r ≈ .35–.41), morphed masculinity negative (r −.47), and measured shape null (b −.03). It also depends on culture and context. Treat it as variable, not as a scoring axis.
4. **Facial adiposity (apparent facial fat) is one of the strongest and most consistent cues** (r −.13 to −.59). The relationship is an inverted U with the optimum at low-normal BMI, roughly 18–20 kg/m² chosen for female faces and 22–24 for male faces. It is measurable from 2D ratios but very sensitive to camera distance and head pitch.
5. **Skin condition matters a lot** (colour homogeneity r > .40 in skin-patch studies). Surface information (texture and colour) contributes independently of shape, and in some datasets more than shape. But it is only measurable with controlled, unfiltered images. **Skin tone or lightness should not be scored**: the evidence is contradictory and culturally loaded, and scoring it would encode colourism.
6. **Symmetry is much weaker than its popular reputation.** The meta-analytic r of .25 shrinks by 30–50 % after publication-bias correction and is near zero in large studies (Van Dongen 2011). It disappears once averageness is controlled (Kleisner 2023; Lee 2025; Jones & Jaeger 2019).
7. **The golden ratio (1.618) and neoclassical canons are not supported.** They are repeatedly contradicted across populations. The best-designed "ideal ratio" work (Pallett 2010) found the optimum is simply the population average. Single-ratio "ideals" explain little, while multivariate and holistic models explain much more.
8. **Holistic beats featural.** Attractiveness is processed holistically, and the effect of a feature depends on the rest of the face. Univariate feature models perform poorly. Theory-driven multivariate geometric models explain about 30–37 % of in-sample variance for female faces and almost none for male faces (Said & Todorov 2011). Out-of-sample they can collapse to ≈ 0 (Jones & Jaeger 2019). Image-based deep models reach r ≈ .90 with a dataset's own consensus (SCUT-FBP5500), against .59–.73 for landmark geometry.
9. **Photo conditions change judgments as much as faces do.** Within-person variation across photos can exceed between-person variation (Jenkins 2011; Todorov & Porter 2014). Close camera distance, wide-angle lenses, head pitch, expression and makeup all shift both measurements and ratings.
10. **Many popular "looksmaxxing" metrics are community conventions or are unsupported**: positive canthal tilt as a universal ideal, golden-ratio masks, "high fWHR = attractive", ideal-eyebrow geometry, buccal-corridor ideals, iris colour, and symmetry as the master cue. Most specific-feature evidence (eyes, lips, nose, chin) comes from single-model Photoshop manipulations. These show *tolerance bands around population norms*, not population effect sizes.

**Bottom line for the engine:** an evidence-based estimate should be (a) a prediction of *panel consensus* for a stated reference population, (b) driven mainly by a holistic appearance model plus a small set of population-referenced, sex-specific, nonlinear feature families (averageness, female femininity, adiposity, skin condition, youthfulness), and (c) reported with three separate uncertainty components: measurement, model, and inter-rater subjectivity. Most named "ideals" should be descriptive only.

---

## 1. Method of this review

**Scope.** All topics in the Team 2 brief. Priority was given to meta-analyses and systematic reviews, then large or multi-country studies, then experiments relevant to measuring faces from photographs.

**Search and retrieval.** Europe PMC REST (abstracts plus open-access full text), NCBI E-utilities (PMC full text), OpenAlex (abstract inverted index, open-access locations), Semantic Scholar, Crossref, and limited web search to locate author-hosted PDFs. Search was by title, DOI and keyword per topic. 146 sources were catalogued. Full text or substantial result sections were read for 19 key papers: Rhodes 2006 meta-analysis, Foo 2017, Jones & Jaeger 2019, Holzleitner 2019 (preprint), Kleisner 2023 (accepted manuscript), Lee 2025, Pallett 2010, Germine 2015, Hehman 2017, Kramer 2018, Coetzee 2014, de Jager 2018, Jones & Kramer 2016, Bryan 2012, Peterson 2022, Zhan 2021, Nakamura 2019, Popenko 2017 and SCUT-FBP5500. The rest are abstract-level and are marked `fulltext_read: false`.

**Verification rule.** A number appears in this report only if it was seen in an abstract or full text (`_notes.md` records where). Some numbers are *derived* by me, for example Spearman–Brown inversions and ceiling calculations; these are labelled "derived". Values that are widely quoted but that I could not verify are explicitly *not used*. The main examples are Langlois et al. 2000's within- and cross-cultural agreement coefficients and Kagian et al. 2008's model correlation. Inaccessible full texts include Langlois 2000, Hönekopp 2006, Schmid 2008 (blocked by a Cloudflare challenge), Dixson & Brooks 2013 (abstract elided by the publisher) and Cunningham 1986. None of them is used for numbers.

**Evidence classes** (used exactly as in the project brief):
(1) directly measurable physical characteristic · (2) statistically supported attractiveness association · (3) subjective/variable human preference · (4) community-specific convention · (5) speculative/unsupported/contradicted.

**Reading effect sizes in this field — four recurrent traps**
- *Rated vs measured traits.* When the same faces are rated for "symmetry" or "masculinity" and for attractiveness, halo effects inflate the correlation. Rhodes (2006) found rated averageness r .47 vs measured r .09. Foo 2017's large coefficients use rated traits.
- *Manipulated vs natural faces.* Morphing a face toward the average or toward femininity and showing both versions side by side produces large effects: averageness 2AFC d = 1.45. The same manipulation in natural rating conditions shifts ratings by less than 0.5 points on a 7-point scale (Jones & Jaeger 2019). Manipulations show *causality* and *direction*, not *real-world importance*.
- *Group-mean vs individual agreement.* Cronbach's α and correlations between group means grow with the number of raters. α = .90 can arise from an inter-rater correlation of only .10 with 80 raters (Hönekopp, via Kramer 2018).
- *In-sample vs out-of-sample R².* In-sample R² of theory models (≈ .3) can fall to ≈ 0 under cross-validation (Jones & Jaeger 2019).

---

## 2. What an attractiveness rating is: agreement, private taste, scale use

### 2.1 Consensus at the group level is very high
- Male and female rater panels correlate r = .99 for both female and male faces (Germine 2015; 200 faces; thousands of web raters). The figure is r = .87 in Holzleitner 2019 (594 women's faces; 16 + 16 raters) and ≈ .74–.80 in SCUT-FBP5500 (5,500 faces; 60 raters) [FT].
- Cross-cultural agreement of group means: r .93 among Asian, Hispanic and White raters of women's faces; .91 for Taiwanese; .94 for Black vs White US raters of Black women's faces (Cunningham 1995) [ABS]. The figure is lower when one culture is unfamiliar with the other's faces. Scottish and Black South African raters agreed at r .75 on Scottish faces but .49 on African faces (Coetzee 2014) [FT]. Raters from low-HDI countries converged less with Czech raters on Czech faces (Kočnar 2019) [ABS]. Langlois et al.'s (2000) 11 meta-analyses concluded that raters agree within and across cultures [ABS; their numeric coefficients not verified].
- **Caution: zero-order group-mean correlations are aggregation-inflated.** They say the *average* is reproducible, not that individuals agree.

### 2.2 Individuals disagree almost as much as they agree
| Study | Data | Statistic | Value |
|---|---|---|---|
| Holzleitner et al. 2019 [FT preprint] | 594 women's faces; 32 raters; 1–7 scale | single-rater ICC | **.30** [.21, .43]; α(32 raters) = .93 |
| Hehman et al. 2017 [FT] | repeated ratings, "youthful/attractive" dimension | variance components | target **31.6 %**; perceiver × target ("personal taste") **34.1 %**; residual 21.1 %; perceiver main effect ≈ 13 % (derived) |
| Germine et al. 2015 [FT] | 547 MZ + 214 DZ twin pairs, 200 faces | agreement of two random raters | **48 % agreement vs 52 % disagreement** (stable variance) |
| Hönekopp 2006 [via Kramer 2018] | 3 experiments | private share of stable variance ("beholder index") | .49 (Exp 1) |
| Bronstad & Russell 2007; Leder et al. 2016; Kramer 2018 | various | beholder index | .41; .36–.40; .31 |
| Kramer et al. 2018 [FT] | 200 celebrity photos, 10 raters ×2 | α = .93; individual test–retest .78 | derived mean pairwise inter-rater r ≈ .57 |

**Interpretation.** Roughly one-third to one-half of a single person's rating reflects what everyone sees. A similar share reflects stable personal taste, and the rest is momentary inconsistency and scale use. The target share rises when the face set is more heterogeneous in age or ethnicity, which explains the higher value in Kramer's celebrity set (Kramer 2018 discusses this).

### 2.3 Where private taste comes from
Individual face preferences are mostly shaped by individual experience: twin model A 22 %, C 0 %, E 78 % (Germine 2015). They are socially organised: spouses, siblings and friends agree more than strangers (Bronstad & Russell 2007). They are culture-specific in feature space. Zhan et al. 2021 modelled 80 individual young men (Western European and East Asian) and decomposed attractive features into shared, culture-specific and individual components. They found attractiveness distinct from both averageness and sexual dimorphism. In Ibáñez-Berganza et al. 2019, participants "sculpting" their preferred face occupied distinguishable regions of face space. Faces are, however, a domain of *relatively high* shared taste compared with art or architecture (Vessel 2018; Leder 2016: private taste 40 % for faces vs 75 % for abstract art).

### 2.4 Scale use, leniency and distributions
- **Rater leniency is large.** In Kleisner 2023's ordered-logit model of individual ratings across 10 countries, between-rater SD (12.24) ≈ between-target SD (11.75). Culture shifts the *level* of ratings (intercept SD ≈ .65–.69) more than the *slopes* of feature effects (largest slope SD ≈ .1) [FT]. Men give lower ratings than women (η² .02–.04; Jones & Kramer 2016).
- **Distributions are sample- and scale-dependent.** SCUT-FBP5500 score distributions per subset were fitted by a *two-component Gaussian mixture*, not a single normal. Per-face rater SD was mostly 0.6–0.7 on a 1–5 scale [FT]. On a 1–7 scale anchored "4 = average", lab faces received means of 2.64–2.71, well below the midpoint (Lee 2025). Coetzee 2014 reported normally distributed mean ratings.
- **Consequence.** Raw scores from different datasets, scales or rater pools are not interchangeable. A displayed "x/10" must be defined by a mapping (e.g., percentile within a reference population), not by any natural zero.

---

## 3. Averageness / typicality

**Core finding (class 2, supported).** Composite (averaged) faces are rated more attractive than most of their constituents, and more so as more faces are averaged (Langlois & Roggman 1990). In real, unmanipulated faces, faces closer to the population mean shape are rated more attractive.

**Effect sizes (Rhodes 2006 meta-analysis, full text).**
- All studies r = .52 (95 % CI .42–.61; 45 face samples). Manipulated faces .67; **real faces .40** (CI .29–.51).
- Best estimate (independent indices, real faces): **r = .37** (CI .24–.49).
- Rated averageness r .47 vs **measured averageness r .09** (5 studies). Rhodes notes that the measurement methods of the time captured "only a limited part of a face's structure and nothing of its fattiness or skin quality".
- No sex difference (male .57, female .41, n.s.). Western = non-Western (.59 vs .59). Little publication bias.

**Modern geometric-morphometric (GM) evidence.** This uses landmark-based Procrustes distance to the population mean.
- Kleisner et al. 2023 [FT]: 1,550 faces, 10 countries, own-culture opposite-sex raters. Distinctiveness lowered attractiveness in both sexes and *all* populations; between-nation slope SD only ≈ .1.
- Lee et al. 2025 [FT] (100 white faces, 400 raters) replicated this. So did Komori 2009 (Japanese faces; "effects were not large"), Kočnar 2019 (Czech faces, 10 rater cultures) and Jones & Jaeger 2019. In Jones & Jaeger, averageness was the most important geometric predictor in a random forest (shape-feature importances: averageness .38, dimorphism .26, symmetry .06).
- Manipulation magnitude: averaging a woman's face raised her rating by b = .39 on a 7-point scale, d = .88 between-subjects (Jones & Jaeger 2019).

**Critiques and qualifications.**
- *Average ≠ optimal.* The mean shape of attractive faces beats the sample mean, and caricaturing it away from the mean increases attractiveness (Perrett 1994). Adaptation experiments support "specific non-average characteristics that are particularly attractive" (DeBruine 2007). A face-space model shows averageness is attractive on some dimensions but not others (Said & Todorov 2011).
- *Confounds in composites.* Averaging also smooths skin and increases symmetry. Averageness survives statistical control of symmetry (Rhodes, Sumich & Byatt 1999), and Kočnar 2019 summarises that it survives control of skin smoothness.
- *Learned norm.* Hadza raters showed no averageness preference for European faces (Apicella 2007). "Average" is defined relative to the faces a perceiver knows. Processing-fluency evidence fits this view: averaged and attractive faces are categorised faster and evoke a smaller N170 (Trujillo 2014).

**Photo applicability: high**, given landmarks and a sex- and population-matched reference mean, under pose and distance control.

---

## 4. Symmetry

**Meta-analysis (Rhodes 2006, FT).** r = .25 overall (CI .16–.33; 63 face samples); .23 for normal faces; rated .30 vs measured .19; female .17, male .26; Western .32 vs **non-Western .11**. Possible publication bias for symmetric blends.

**Challenges (strong).**
- **Publication bias** (Van Dongen 2011, meta-analysis): correcting reduced effect sizes by 30–50 %. "When considering the few relatively large [studies] with sample size over 100 only, effect sizes were nearly zero." Associations are stronger when asymmetries are visible.
- **Confounding with averageness and masculinity.** Asymmetry and distinctiveness correlate (r .27–.29; Kleisner 2023). Once distinctiveness is modelled, asymmetry has no effect: "the direct causality … is monopolized by distinctiveness". The same holds in Lee 2025, Jones & Jaeger 2019 (symmetrised faces rated d = .07, n.s.; shape symmetry "uninformative" in random forest) and Bronstad 2008 (explicit symmetry measure uncorrelated with judgments). Scheib 1999 found the symmetry–attractiveness link persisted in *half-faces*, where symmetry cannot be seen, and that symmetry correlated with masculine features. Rhodes 2007 found symmetry's appeal largely explained by perceived health.
- **Measurement.** Most "fluctuating asymmetry" indices include directional asymmetry, and few demonstrate repeatability (Rhodes 2006). From photographs, head yaw/roll, lighting and expression asymmetries are of the same order as natural asymmetry.
- One partial counter-example: in Japanese *male* faces, symmetry and averageness contributed equally (Komori 2009).

**Verdict.** Class 2 "weak association", *disputed* as an independent cause. The popular claim that symmetry is the master cue of beauty is class 5. Engine: describe the asymmetry index with its measurement uncertainty, flag only large asymmetries, and give no separate score bonus.

---

## 5. Sexual dimorphism

### 5.1 Femininity in female faces — supported (class 2)
- Meta r = **.64** (CI .51–.74; 18 samples). Normal and manipulated faces give the same value (.64). Independent indices .58. Western .73, non-Western .57 (Rhodes 2006).
- Natural faces, rated femininity: zero-order r = .87; partial r = .72 (β = .70) controlling age, averageness, symmetry and adiposity (Foo 2017, Tables 1 and 3; 80 Australian women). Note this is a rated trait. [Corrected in review 2026-12-02: the .72 is the regression-derived partial r, not the zero-order r.]
- *Measured* GM femininity: b = .24 [89 % CI .16, .32] across 10 countries (Kleisner 2023); significant in Lee 2025. Both male- and female-face femininity was attractive in Kočnar 2019.
- Cross-culturally, men in all 28 countries preferred feminised over masculinised female faces. *Strength* varied, and national health explained 50.4 % of between-country variance (Marcinkowska 2014).
- *Saturation:* in 2AFC, extra feminisation of natural faces was chosen *less* often than the original (d = .34). Rated attractiveness did not change (d = .11 n.s.) (Jones & Jaeger 2019). Model as diminishing returns, not linear.
- Correlates: femininity overlaps with youthfulness, low adiposity, facial contrast (Russell 2009), fuller lips, larger eyes and smaller chin and nose (Rhodes 2006 citing Johnston & Franklin 1993; Nakamura 2019).

### 5.2 Masculinity in male faces — disputed / variable (class 3)
| Evidence type | Result |
|---|---|
| Meta-analysis, all (Rhodes 2006) | r = −.12 (CI −.35, .14) — heterogeneous |
| Normal faces, mostly rated masculinity | r = +.35 (CI .23–.45; N = 10); possible publication bias against small effects |
| Morphed sex continua | r = −.47 (feminised male faces preferred; Perrett 1998) |
| Rated masculinity, Foo 2017 | zero-order r = .30; partial r = .41 (β = .35) controlling age, averageness, symmetry, adiposity |
| Measured GM masculinity, Kleisner 2023 (10 countries) | b = −.03 [−.10, .05] (null) |
| Measured, Lee 2025 | null (estimate −.013, SE .138) |
| Measured, Kočnar 2019 | more *feminine* male faces rated more attractive |
| 2AFC preference, Jones et al. 2018 (N = 584 women) | masculinised preferred over feminised, especially for short-term relationships |

**Moderators.** Preferences for exaggerated sex-typicality were found only in highly developed, urban populations among 12 societies (Scott 2014). Women's masculinity preferences are stronger with higher national health, HDI and sociosexuality (Marcinkowska 2019; 4,483 women, 34 countries). Mating context matters (short- vs long-term).
**Menstrual-cycle shifts** are disputed: Gildersleeve 2014 meta-analysis is supportive, but Wood 2014 meta-analysis concluded the shifts appear to be artefacts. The largest longitudinal study found no compelling hormone link (Jones 2018). This is rater-side anyway and irrelevant to scoring a face.
**"Masculinity signals good genes/immunity"** is unsupported: masculinity is unrelated to MHC heterozygosity in 1,233 3D faces and scales with height in both sexes (Zaidi 2019). Foo 2017 found weak and mixed health links.

**Engine implication.** Do not score male masculinity as "more is better". Describe it as a population percentile. If it is used at all, allow only a weak inverted U with wide uncertainty.

---

## 6. Facial adiposity, BMI cues and facial width-to-height ratio

### 6.1 Adiposity — supported (class 2), measurable (class 1)
- **Validity.** Perceived facial adiposity tracks BMI or % body fat with meta-analytic r = .71 (n = 458; de Jager 2018 [FT]). Quantifiable 2D cues of BMI are the width-to-height ratio, perimeter-to-area ratio and cheek-to-jaw-width ratio. All three relate to BMI in men; WHR and CJWR do in women (Caucasian and African samples, Coetzee 2010).
- **Attractiveness.** Correlations across studies tabulated by de Jager 2018 range from r −.13 to −.59. Foo 2017 (rated adiposity): zero-order r −.50 (men) and −.58 (women) (Table 1, which is what de Jager lists); the regression table's −.50/−.35 are partial correlations controlling age, dimorphism, averageness and symmetry, so there is no discrepancy. [Corrected in review 2026-12-02.] Measured BMI gives b = −.18 for women across 8 countries, except African samples, where there was no effect; in Namibian men higher BMI was *more* attractive (Kleisner 2023).
- **Shape of the curve.** Inverted U. In interactive transform tasks, optimal BMI for female faces was 18.2–20.0 and for male faces 22.5–23.8 (Coetzee 2011; Re & Perrett 2014; Re & Rule 2016; via de Jager table). Women chose lower adiposity for female attractiveness than for female health (Coetzee 2011). The attractiveness optimum is thinner than the leadership optimum (Re & Perrett 2014). The just-noticeable change is about 1.3–1.6 BMI units (Re et al. 2013 and Re & Rule 2016, via de Jager 2018).
- **Moderators.** Rural Malaysia, El Salvador and groups without internet access preferred higher adiposity in *female* faces (d .69–.97) but not in male faces.
- **Photo caveat.** Close-range / short-focal-length capture distorts face shape: in Třebický 2016 the 50 mm images had a *smaller* measured fWHR (the face outline looks narrower relative to central features), and selfie distance enlarges the nose (Ward 2018). So 2D adiposity proxies are biased by capture distance. Head pitch changes jaw and neck contours. [Corrected in review 2026-12-02: the earlier text said close range "widens" the face, which is the opposite of the cited evidence.]

### 6.2 Facial width-to-height ratio (fWHR)
- Meta-analyses (Geniole 2015): fWHR relates to perceived threat r .46, dominance r .20, masculinity (men) r .35, **attractiveness r −.26** (721 faces; stronger when women judge), and BMI r .31. The sex difference is tiny (d = .11, n = 10,853).
- There was no dimorphism in White European faces measured with 2D, 3D and calipers (Kramer 2012), and a meta-analysis found little dimorphism in faces (Kramer 2017). fWHR did not predict 55 self-reported behavioural scales in 137,163 people (Kosinski 2017). Higher fWHR men were more often chosen for short-term relationships at speed dating (Valentine 2014).
- Focal length changes measured fWHR (Třebický 2016).
- **Verdict.** The association with attractiveness is small and negative and largely redundant with adiposity. The community claim "high fWHR = attractive/masculine" is class 5. Describe only.

---

## 7. Skin: homogeneity, texture, colour, contrast — and makeup

**Homogeneity and texture (class 2, supported, but photo-fragile).**
- Cheek-skin images of 170 women aged 11–76 (353 raters): colour homogeneity, driven by melanin and haemoglobin distribution, correlated with attractiveness, health and youthfulness, **all r > .40** (Matts 2007).
- Co-occurrence texture homogeneity predicts male raters' attractiveness ratings of women (Fink 2001). Apparent health of cheek skin predicts male facial attractiveness independent of shape (Jones 2004). Cheek-only ratings predict whole-face age, health and attractiveness of 160 men aged 10–70 (Fink 2012).
- Acne was the first thing noticed by 65–75 % of viewers and shifted trait attributions negatively (Ritvo 2011).
- These effects are strongly confounded with age, rely on one research network for much of the data, and need high-resolution, evenly lit, unfiltered and makeup-free images. Consumer selfies often apply skin smoothing.

**Colour (class 2 in manipulations, disputed in natural variation).**
- When manipulating calibrated Caucasian faces to look healthy, people increase redness, yellowness and lightness (Stephen et al. 2009, both papers). Carotenoid colouration is preferred over melanin, especially in female faces (Lefevre & Perrett 2015).
- In *natural variation*, skin colour did not significantly predict attractiveness in Foo 2017's colour-only regression: partial r for yellowness .18 (men, p = .07), .10 (women). Zero-order correlations for men were significant, however: yellowness r .23 (p = .02) and lightness r −.28 (p = .01) (Foo 2017, Table 1). [Corrected in review 2026-12-02: the earlier text presented the partial r values as plain correlations.]
- Lightness preferences are contradictory. Darker skin was preferred in Fink 2001. Black South African raters relied more on colour cues than shape cues for African female faces (Coetzee 2014).
- **Engine decision: do not score skin tone or lightness.** The evidence is weak and contradictory, smartphone white balance invalidates it, and it carries a serious colourism risk. Redness or evenness may be described only under calibrated capture.

**Facial contrast (class 2).** Women have greater luminance contrast between eyes and lips and the surrounding skin. Contrast increases perceived femininity, declines with age, and makes faces look younger when increased (Russell 2009; Porcheron 2013). Redder, higher-contrast lips increase female attractiveness (Stephen & McKeegan 2010). Makeup directly increases contrast, so contrast metrics on made-up faces measure cosmetics.

**Makeup (class 2).**
- Self-applied cosmetics explained 2 % of attractiveness variance vs 69 % for identity (Jones & Kramer 2015).
- Professional makeup explained 33 % (YouTube models) and 25 % (supermodels) vs identity 45 % and 43 %. There were large cosmetics × identity interactions (η² .14, .23), and less attractive models gained more (r −.53/−.48 for female/male raters in Study 1; −.40/−.42 in Study 2) (Jones & Kramer 2016, FT).
- Implication: makeup should be detected or flagged. It shifts skin, contrast, lip and brow metrics more than it shifts overall attractiveness.

---

## 8. Proportions: golden ratio, neoclassical canons, "new golden ratios", single-ratio ideals

**Golden ratio (phi ≈ 1.618) — contradicted (class 5).**
- Kiekens 2008a: 64 adolescents rated by 76 lay people. Only 4 of 19 Ricketts golden proportions related to ratings; together they explained 16 % of variance, "too small to be of clinical importance".
- Rossetti 2013: 3D stereophotogrammetry of 400 adults, extremes analysed. 9 of 10 ratios were unrelated to attractiveness, and 7 of 10 differed from 1.618.
- Alam 2015: 286 Malaysian students. Only 17.1 % had a facial index classed as "ideal". There was no association with the students' *self-evaluation* of their own appearance; attractiveness was not rated by others.
- Mantelakis 2018: professional Black models. Only 1 of 12 ratios was near phi, with no correlation.
- Zwahlen 2022: Hong Kong Chinese 3D photos. Few "ideal" parameters were related to attractiveness.
- Khoshab 2022: raw data from 27 studies across 6 ethnic groups. "No ethnic/gender group showed consistent approximation of the 'ideal'."
- Holland 2008: the Marquardt Phi mask describes "masculinized white women as seen in fashion models" and is "ill-suited for non-European populations".
- Pro-phi sources are largely argumentative, without data (Prokopakis 2013) or historical (Ricketts 1982). Schmid et al. 2008 built an attractiveness index from canons, symmetry and golden ratios, but its full text could not be accessed, so no numbers are used.
- A 2024 systematic review (Londono) has an internally inconsistent abstract and should be treated cautiously.

**Neoclassical canons — community/professional convention (class 4), not descriptive of real faces.**
- In 153 young North American Caucasians, the best-fitting canons held in only about 40 % (interorbital = nose width) and 37 % (nose width = ¼ face width). The vertical thirds rarely showed equality of more than two parts (Farkas 1985).
- Of 27 "ideal" frontal ratios and 26 profile angles from the literature, 2 ratios and 3 angles correlated with adolescents' attractiveness, together 28.7 % of in-sample variance (Kiekens 2008b).

**"New golden ratios" = the population average (class 2, limited).**
- Pallett, Link & Lee 2010 [FT] varied eye–mouth distance and interpupillary distance within the same faces. Each face was most attractive when eye-to-mouth distance was ≈ 36 % of face length (hairline–chin) and IPD ≈ 46 % of face width (inner ear edges).
- These optima equal the mean of 40 Caucasian female faces (.36, SD .017). A quadratic fit gave R² = .83 for one face set.
- Limitations: female Caucasian faces only, 20–42 mostly female student raters per experiment, and hairline-dependent measures.
- Message: an inverted U around the *population average*, and the optimum is "constant across faces".

**Single-ratio ideals vs multivariate models (class 2).**
- In 594 women's faces, univariate theory models performed relatively poorly. A combined top-down model (asymmetry, averageness, dimorphism, BMI, sparseness) explained 34.4 %. A data-driven face-space model (shape plus colour principal components) explained 55.6 %, and both together 62.7 %. Of the 14 PCs retained in every resample, 10 were colour PCs. Cross-validated RMSE was .47 vs .46 (Holzleitner 2019).
- For synthetic faces: female top-down R² .37 vs face-space .62; male .04 vs .71 (Said & Todorov 2011, via Holzleitner).
- A random forest on measured averageness, dimorphism and symmetry reached train R² .31 but **test R² −.01** (Jones & Jaeger 2019).
- **Implication.** Fixed numeric "ideals" should never be scoring targets. Proportions are best represented as population percentiles feeding a typicality or holistic model.

---

## 9. Regional features

### 9.1 Eye region
- **Importance.** The eyes are the strongest part-predictor of whole-face attractiveness, even at 20 ms exposure (Saegusa 2016), and in part-to-whole prediction (Gao 2025). They attract the most fixations (Kwart 2012). This is class 2, but *region* importance does not tell us which geometric eye metric matters.
- **Eye size and openness.** Larger eyes are attractive in a data-driven East-Asian model for both sexes, interpreted as a femininity preference (Nakamura 2019). Eye size was less salient than brows and jaw in a conjoint study (Mogilski 2018). Direction is supported; there is no population effect size.
- **Spacing.** Pallett 2010 found an inverted U with the optimum IPD/face width at .46, the average. Naran 2018 found +10 % intercanthal width rated more attractive (16 female faces; 490 MTurk raters). Attractive composites had wide-set eyes (Rhee 2012). Disputed; treat as typicality.
- **Canthal tilt / palpebral fissure inclination — weak and ethnicity-dependent (class 4 as a "positive tilt ideal").**
  - Rhee 2012 measured *seven composites*. Attractive Asian composites had a *less* steep slant than average Asian composites, while attractive Caucasian and African composites had a *steeper* slant.
  - Bashour & Geist 2007: Photoshop-accentuated medial canthal tilt was chosen 93 % of the time in forced choice (single study, n not reported in the abstract).
  - Wang 2026: in 3,517 SCUT faces, AI-derived scores were higher with larger canthal tilt. The primary outcome is a model's output; the abstract reports that sensitivity analyses with mean human ratings and age adjustment "generally supported" the main pattern. The sample is East-Asian and the study unreplicated.
  - Canthal angle also changes with head pitch, expression, age-related lid laxity and ethnicity. **Do not score against a fixed "positive tilt" target.**
- **Limbal ring** (class 2, disputed by scarcity of evidence). Dark, distinct rings raised attractiveness in manipulations (Peshek 2011; Brown & Sacco 2018). They are not measurable reliably from ordinary photos.
- **Sclera, pupil and iris.** In 60 women's eye regions (80 raters), iris colour was unrelated to attractiveness. Whiter sclera and larger pupils were associated with younger perceived age and higher attractiveness, and eye-region attractiveness fell strongly with age (Gründl 2012). "Blue eyes are more attractive" is class 5.
- **Scleral show and upper-eyelid exposure.** No peer-reviewed attractiveness study with usable effect sizes was located in this review. Treat as descriptive only (gap).

### 9.2 Eyebrows
- The canonical "ideal eyebrow" (start above the ala, apex above the lateral limbus, tail on the ala–canthus line) comes from narrative reviews at Level of Evidence V. It traces back to make-up-artist conventions of the 1970s (Ding 2021; Yalçınkaya 2016). Class 4.
- Preference is rater-age dependent: under-30s preferred lower, laterally peaking brows, and over-50s arched brows. "There is not one single beauty ideal for eyebrows, but at least three" (Feser 2007; 357 raters). Class 3.
- Eyebrow thickness was among the most salient features in a conjoint study (Mogilski 2018). Attractive composites had lower brows (Rhee 2012). A downward head tilt creates *illusory* lowered brows (Witkower & Tracy 2019).
- Engine: describe only; brows are grooming-modifiable.

### 9.3 Lips
- Fuller lips are a feminine and youthful cue: computer-generated beautiful female faces have fuller lips (Rhodes 2006 citing Johnston & Franklin 1993), and lip height loss predicts looking older (Gunn 2009).
- Popenko 2017 [key points read] used morphs of 20 white women ranked by 150 and 428 raters. The most attractive configuration was +53.5 % lip area, upper:lower ratio 1:2 (2:1 least attractive), and lip area ≈ 9.6 % of the lower face third. These are relative rankings of synthetic morphs, single lab, female only.
- Preferred fullness differs by country, ethnicity and profession (Heidekrueger 2017; 1,011 respondents, 35 countries).
- Redder, higher-contrast lips increase female attractiveness (Stephen & McKeegan 2010).
- Engine: describe; any female-specific fullness term must be weak and saturating. Present no single "ideal ratio".

### 9.4 Nose
- Smaller noses are attractive in a data-driven East-Asian model (Nakamura 2019).
- Profile manipulations show tolerance bands around the norm (Rezaei 2021: normal or small nose acceptable).
- Nose width is strongly ethnicity-dependent (Farkas 1985 canons fail).
- Short camera distance inflates apparent nose size (Ward 2018).
- Engine: describe as a population percentile only, with a capture-distance gate.

### 9.5 Chin, jaw, gonial angle
- **Sagittal chin.** Using an idealised profile silhouette altered in 2 mm steps (−24 to +12 mm), the ideal soft-tissue pogonion lies on or just behind a true vertical through subnasale. ±4 mm was "essentially unnoticeable", and surgery was desired beyond +6 mm or −10 mm (Naini 2012). Protrusion was judged worse than retrusion, and lower-lip position modifies chin perception (Modarai 2013) — an explicit feature interaction.
- **Jaw prominence.** It is more attractive in male than in female faces, with the reverse for female faces (Mogilski 2018; small to moderate effects). This sits uneasily with null whole-face masculinity effects in GM studies (Kleisner 2023). Disputed.
- **Gonial angle.** No peer-reviewed attractiveness study with population-level effect sizes was located in this review (gap). It requires a true lateral view and is unreliable from frontal photos. Descriptive only.

---

## 10. Profile, orthodontic and dental aesthetics

- **Profile convexity.** In silhouettes, the population-normal mandibular position (SNB 78°) was most attractive, with attractiveness falling as it diverged. A mild Class III (+5°) was rated more attractive than a mild Class II (−5°). 74–78 % would seek treatment at ±10° (Johnston 2005).
- **E-line (Ricketts).** Preferred lip position behind the E-line was −2.58 mm (European American judges), −3.28 (Hispanic American), −3.45 (Japanese) and −2.13 (African, more protrusive). Judge and patient ethnicity and sex mattered (Nomura 2009). A male silhouette showed a broad acceptable plateau; attractiveness dropped only beyond about −12/−14 mm or 0/+2 mm, and relative lip prominence was preferred over retrusion (Naini 2021). Japanese cephalometric norms differ from Japanese stated preferences, which lean to "white-like features" (Bronfman 2015 SR) — a sign of media and cultural influence.
- **Holdaway and other cephalometric analyses.** These rely on hard-tissue landmarks from lateral cephalograms. They were not reviewed in depth, and no photo-based validation was located. 2D frontal photos cannot measure them, and even lateral photos only approximate soft-tissue versions.
- **Design pattern of this literature.** Most studies take one model or one average silhouette, apply Photoshop increments, and use 60–180 raters (e.g., Shoukat Ali 2021; Seo 2021, with intrarater ICC .63). They establish *tolerance thresholds around a norm* (inverted U or plateau), not population effect sizes, and generalisability is low.
- **Dental (smile).** Lay people could not detect a 4 mm maxillary midline deviation. They detected incisal-plane cant at 3 mm, lateral-incisor narrowing at 4 mm, and judged gingiva-to-lip distance unattractive at 4 mm (orthodontists 2 mm) (Kokich 1999). A systematic review: midline deviation up to 2.2 mm is acceptable, and with *real* smiles, buccal corridor size and smile arc alone do not seem to affect attractiveness (Janson 2011). A meta-analysis found extraction does not change aesthetic scores or buccal corridors (Cheng 2016). "Excessive gingival display > 2 mm" is a clinical definition, class 4 (Maleki 2024).
- **Engine.** Profile and dental metrics are descriptive only, and only from appropriate captures (lateral, smiling close-up).

---

## 11. Expression, youthfulness and ageing, hair and facial hair

**Expression (class 2).**
- Smile intensity strongly affects attractiveness choices: "a happy facial expression could even compensate for relative unattractiveness" (Golle 2014).
- Variance due to expression is smaller than variance due to identity (Morrison 2013, via Jones & Jaeger 2019).
- For *sexual* attractiveness, happiness was the most attractive female expression but among the least attractive male expressions, while pride was most attractive in men (Tracy & Beall 2011; N = 1,041).
- Front views were preferred over ¾ views only for happy, attractive faces (Main 2010).
- Engine: expression is a *state*, not a trait. Standardise capture (neutral) for structural metrics and report smiling separately.

**Youthfulness (class 2).**
- Attractiveness, youthfulness and health form one judgment dimension (Hehman 2017).
- Younger faces were rated more attractive, and attractive faces were judged younger than their true age (Kwart 2012; 128 faces aged 20–89).
- In age-diverse samples, female attractiveness declined with age (Kleisner 2023).
- Markers of looking older for one's age: skin wrinkling, hair greying, lower lip height and sun damage (Gunn 2009; 102 twin pairs + 162 women), reduced facial contrast (Porcheron 2013), uneven skin colour (Matts 2007), and less-white sclera (Gründl 2012).
- Ageing involves volume loss and redistribution, bone resorption and texture change (Coleman & Grover 2006, expert review).
- **Engine: any score must be age-referenced, or it silently becomes an age detector.**

**Hair and facial hair (class 3).**
- **Beards** did not make men more attractive to NZ European or Samoan women, but did make them look older, higher-status and more aggressive (Dixson & Vasey 2012). Beard appeal is *negative frequency-dependent* — more attractive when rare (Janif 2014). Women's preferences are ambiguous, while men want more facial hair for themselves (Jach & Moroń 2020). There is no cycle effect (Dixson 2018).
- **Scalp hair.** Less cranial hair made men look older and less attractive (Muscarella & Cunningham 1996). The same 13 bald men were rated more attractive with a toupee (d = .67; Henss 2024, open-review platform). Shaved heads read as more dominant (Mannes 2012).
- **Women's hairstyles.** Long and medium hair increased attractiveness relative to no visible hair (Mesko & Bereczkei 2004).
- Most of the attractiveness literature *masks hair* (e.g., Holzleitner, Foo), so scores from hair-visible photos are not comparable with it.
- Engine: describe; use for occlusion-aware uncertainty. Exclude from the structural score or mask hair.

---

## 12. Holism, feature interactions, and how much geometry explains

- **Holistic processing.** In the composite paradigm, the top half of a face looks more attractive when aligned with an attractive bottom half. The effect vanishes when the halves are misaligned or inverted (Abbas & Duchaine 2008). How informative a region is depends on whether it is seen alone or in the whole face (Santos & Young 2011).
- **Documented interactions:**
  - lower lip × chin prominence (Modarai 2013);
  - cosmetics × identity, where less attractive faces gain more (Jones & Kramer 2016);
  - head orientation × expression × attractiveness (Main 2010);
  - strong correlations among facial distances in preferred faces (Ibáñez-Berganza 2019);
  - averageness "attractive in some dimensions but not others" (Said & Todorov 2011).
  - *Counter-example:* Pallett 2010 found the optimal length ratio independent of the width ratio and constant across faces with different features — some proportions behave additively within a face.
- **Geometry vs surface.**
  - Both shape-only and surface-only versions independently predict ratings of the original faces. Surface information was *more* important for male attractiveness in Western faces (Torrance 2014).
  - In 400 synthetic East-Asian faces, shape-only ratings correlated ρ .93 (male) and .86 (female) with full ratings, and reflectance-only ratings .41 (male) and .81 (female) (Nakamura 2019). The direction of the sex difference conflicts with Torrance (disputed).
  - In Holzleitner 2019, 10 of the 14 robust predictors were colour PCs.
  - SCUT-FBP5500: landmark geometry gives r .59–.73 with consensus; full-image CNNs give r ≈ .90.
- **Variance explained by measurable geometry (best estimates).**
  - Classic "big three" plus BMI in real women's faces: ≈ 33–37 % in-sample (Holzleitner 34.4 %; Kleisner 33 % including nation intercepts, 42 % with BMI and height; Said & Todorov female .37).
  - Male faces: Said & Todorov top-down only .04.
  - Out-of-sample: as low as ≈ 0 (Jones & Jaeger).
  - Landmark-based ML on a large dataset: r ≈ .6–.7, i.e., R² ≈ .35–.5 (SCUT shallow models).
  - Adding appearance (texture, colour, hair, expression) raises this to r ≈ .9 within-dataset.

---

## 13. Computational attractiveness prediction

| Approach | Data | Reported accuracy | Source |
|---|---|---|---|
| Early ML on measured features | small rated sets | r = .65 with mean ratings | Eisenthal 2006 |
| Automatic feature-based ML | — | "human-level", "highly correlated" (number not verified) | Kagian 2008 |
| Image PLS / PCA-distance perceptron | — | "indistinguishable from human ratings"; image factors = averageness and dimorphism; symmetry unimportant | Bronstad 2008 |
| Geometric features (86 landmarks) + LR/GR/SVR | SCUT-FBP5500, 5,500 faces, 60 raters | PC .59–.67 (all); .61–.73 per subset | Liang 2018 |
| CNN (AlexNet / ResNet-18 / ResNeXt-50) | same | PC .863 / .890 / .900; MAE .23; RMSE .30 (1–5 scale) | Liang 2018 |
| Theory-driven vs face-space regression | 594 women | CV RMSE .47 vs .46; in-sample R² .34 vs .56 | Holzleitner 2019 |
| Random forest on GM averageness/dimorphism/symmetry | 109 women | test R² −.01 (train .31) | Jones & Jaeger 2019 |
| StyleGAN latent + >1M judgments, 34 attributes | 1,000 generated faces | most attributes R² .5–.8, near split-half ceilings | Peterson 2022 |

**Limits.**
- (a) Models predict *the consensus of the dataset's rater pool*. SCUT: 60 raters aged 18–27 recruited by a Chinese university team. Their correlation with another culture's or individual's ratings is bounded as in §2 and §17.3.
- (b) Image models absorb hair, makeup, expression, lighting, image quality and ethnicity/age composition of the training set. They can learn photo artefacts and dataset-specific biases.
- (c) Within-dataset r ≈ .90 says nothing about robustness to new capture conditions (§14).
- (d) Automatic vs manual landmarks give highly correlated GM metrics, but fWHR and dimorphism estimates can differ between White and East-Asian faces (Jones, Schild & Jones 2021 preprint).
- (e) Dataset and licensing issues are covered by Team 15.

---

## 14. Photographic factors

- **Within-person variability.** Across ambient photos, within-person variability in attractiveness *exceeded* between-person variability (Jenkins 2011). Image-to-image variance in social judgments was comparable to or larger than person-to-person variance (Todorov & Porter 2014).
- **Camera distance.** The same 18 men photographed simultaneously at 45 cm vs 135 cm were rated lower on attractiveness, trustworthiness and competence in the near condition. The effect was not explained by fWHR or explicit knowledge of distance, and warping far images to near-image geometry reproduced it (Bryan, Perona & Adolphs 2012).
- **Focal length.** At 50 mm vs 85/105 mm, the same 45 people were rated less attractive and less sex-typical; fWHR was smaller and GM shape differed (Třebický 2016; 369 raters). Selfie-distance photos inflate nose size (Ward 2018).
- **Head pitch.** Tilting female faces down increased perceived femininity and attractiveness, while tilting male faces up increased masculinity (Burke & Sulikowski 2010). A downward tilt raises perceived dominance through illusory lowered, V-shaped brows. This was 5 studies with N = 1,517, replicated in a small-scale society (Witkower & Tracy 2019; Witkower 2022; also Torrance 2020).
- **Lighting.** Lighting direction and colour change skin homogeneity, texture and colour metrics. All skin-cue studies used standardised diffuse lighting and ColorCheckers. Detailed optics are covered by Team 6.
- **Engine.** Treat any single photo's estimate as one draw from a person-level distribution. Aggregate multiple frames or captures. Gate on pose, distance and expression, and propagate residual capture uncertainty.

---

## 15. Does attractiveness signal health? (brief, for messaging)
- Foo 2017 measured immune function, oxidative stress and semen quality in 181 people. There was little evidence that female appearance predicts health. In men, masculinity related to one semen-quality component and averageness *negatively* to another, and there were no immune or oxidative-stress links.
- Masculinity is unrelated to MHC heterozygosity (Zaidi 2019). Symmetry effects are bias-inflated (Van Dongen 2011).
- Adiposity is the one cue with consistent health links (de Jager 2018).
- **The engine must not present attractiveness features as health indicators** (class 5).

---

## 16. Consolidated lists

### 16.1 Supported findings (class 1–2, replicated)
1. Group-mean ratings are highly reliable and agreed across rater sex and largely across cultures (AGREE-01).
2. Shape averageness/typicality → higher attractiveness; r ≈ .37–.40 for real faces; consistent in 10 countries (AVG-01, AVG-03).
3. The average is attractive but not optimal (AVG-02).
4. Female facial femininity → higher attractiveness (meta r .64; measured b .24), saturating (DIM-01).
5. Facial adiposity → lower attractiveness, inverted U with low-normal optimum (ADI-01); facial adiposity is visible from 2D (ADI-02).
6. Skin colour homogeneity and texture → higher attractiveness, health and youth (SKN-01); facial contrast cues femininity and youth (SKN-04).
7. Youthful appearance ↔ attractiveness (YOUTH-01); identifiable ageing markers (YOUTH-02).
8. Smiling raises attractiveness (EXP-01).
9. Makeup effects are small relative to identity when self-applied (COS-01).
10. Eye region is the dominant part-cue (EYE-01).
11. Multivariate and holistic models beat univariate ratios; holistic processing and feature interactions are real (PROP-04, HOL-01).
12. Image models predict dataset consensus far better than landmark geometry (MODEL-01).
13. Photo distance, focal length, head pitch and image choice materially change ratings and measurements (PHOTO-01..03).
14. Profile and chin, and dental features: inverted U or tolerance bands around population norms; lay thresholds are coarse (CHIN-01, PROF-01, DENT-01).
15. Optimal feature spacing equals the population average (PROP-03).

### 16.2 Disputed findings
1. Male facial masculinity → attractiveness (sign depends on method, culture and context) (DIM-02).
2. Symmetry as an independent cue (r ≈ .25 meta vs ≈ 0 in large GM studies) (SYM-01).
3. Menstrual-cycle shifts in masculinity preference (DIM-04).
4. Skin yellowness/redness in natural variation (SKN-02).
5. Relative weight of shape vs surface by face sex (MODEL-02).
6. Interocular spacing optimum (average vs slightly wider) (EYE-03).
7. Limbal-ring effect (EYE-05).
8. Male jaw prominence (JAW-01).
9. Canthal tilt as an attractiveness cue (EYE-02).

### 16.3 Unsupported hypotheses / contradicted popular claims (class 5 or class 4 conventions without support)
1. **Golden ratio / Phi mask** defines beauty (PROP-01).
2. **Neoclassical canons** / equal thirds as ideals (PROP-02).
3. **Symmetry is the master cue** of beauty and an honest signal of good genes (SYM-03).
4. **High fWHR is masculine and attractive** (FWHR-02); fWHR is in fact slightly *negatively* related to attractiveness (FWHR-01).
5. **Positive canthal tilt is a universal ideal** (EYE-02; evidence = 7 composites, one forced-choice study, one AI-score correlation, ethnicity-reversed).
6. **A canonical ideal eyebrow** (BROW-01).
7. **Narrow buccal corridors / consonant smile arc are essential** (DENT-02).
8. **Blue (or particular) iris colour is more attractive** (EYE-06).
9. **Lighter (or darker) skin is universally more attractive** (SKN-03).
10. **Facial masculinity signals immunocompetence** (DIM-05); **attractiveness reliably signals health** (HEALTH-01).
11. **A fixed lip ratio (e.g., 1:1.6) is ideal**: the one quantitative study found 1:2 for white female morphs, and preferences vary by culture (LIP-01).

---

## 17. Implications for the Aesthetica methodology

### 17.1 Which feature families have defensible evidence, and with what relative importance

Magnitudes below are zero-order associations with *consensus* ratings, from §§3–12. They overlap heavily — femininity, youth, low adiposity, averageness and skin quality co-vary — so **they are not additive weights**. The importance tiers are Team 2's ordinal judgement for a standardised frontal photo.

| Feature family | Evidence | Direction & shape | Approx. magnitude (best source) | Sex | Engine role | Tier |
|---|---|---|---|---|---|---|
| Averageness / typicality (shape) | class 2, supported, multi-country | more typical → better; mean ≠ optimum; saturate | r ≈ .37–.40 (meta, real faces); consistent GM slopes in 10 countries | both | **score** (population- and sex-referenced) | A |
| Femininity (shape + contrast) | class 2, supported | more feminine → better, diminishing returns | meta r .64 (rated); GM b ≈ .24 (measured) | **female only** | **score** (saturating) | A (F) |
| Masculinity | class 3, disputed | method/culture dependent; maybe inverted U | −.47 … +.35; measured ≈ 0 | male | **describe** (or very weak inverted U with wide CI) | C |
| Facial adiposity | class 2, supported | inverted U, optimum low-normal BMI | r −.13 … −.59; b −.18 (women, measured BMI) | both (optimum differs by sex) | **score** (nonlinear, sex-specific; never as weight advice) | A |
| Youthfulness | class 2, supported | younger-for-age → better | part of the same judgment dimension (Hehman) | both (stronger decline for women) | **score only age-referenced** (compare within age band) | A* |
| Skin homogeneity / texture | class 2, supported; photo-fragile | more even/smooth → better | r > .40 (cheek patches; age-confounded) | both | **score under an image-quality gate**, else "not assessable" | A/B |
| Facial contrast | class 2 | higher → more feminine/younger | not quantified | both (feminine cue) | describe (makeup-confounded) | B |
| Eye region (size, openness, spacing) | class 2 for region; specific metrics weak | larger/open eyes; spacing near average | eyes = strongest part-predictor; no metric-level r | both (size more for F) | via holistic model; describe metrics | B |
| Lips (fullness) | class 2 direction; class 3 amount | fuller (F) with saturation | no population r | mainly F | describe / weak F term | B− |
| Nose (relative size) | class 2 limited | smaller relative to population | no population r | both (F stronger) | describe (percentile) | C |
| Chin / jaw | class 2 (profile) / disputed (frontal jaw) | inverted U around norm; jaw sex-specific | ±4 mm tolerance (profile) | sex-specific | describe | C |
| Symmetry | class 2 weak, disputed | only large asymmetry matters | ≈ 0 independent of averageness | both | **describe** + flag large asymmetry | C |
| fWHR | class 2 small (negative); class 5 popular claim | higher → slightly less attractive | r −.26 (via adiposity) | mainly M | describe | — |
| Thirds / canons / golden ratio | class 5 / class 4 | none (population mean optimal) | 16–29 % in-sample variance from best subsets; ≈ 0 elsewhere | both | **describe as percentiles only; never score vs ideals** | — |
| Canthal tilt, brow geometry, lip ratio ideals | class 4 | convention | — | — | describe; label as convention | — |
| Profile angles, E-line, gonial angle | class 2/3 (lateral only) | inverted U / plateau, ethnicity-dependent | thresholds | both | describe only with lateral capture | — |
| Dental / smile metrics | class 2 thresholds; class 4 definitions | threshold | lay thresholds 3–4 mm | both | describe only with smiling capture | — |
| Expression | class 2 (state) | smiling ↑ | large within-person | both (sexual-attractiveness context differs) | **control at capture**; report separately | state |
| Hair / facial hair | class 3 | fashion/frequency dependent | toupee d .67; beards not more attractive | sex-specific | describe; mask or flag | state |
| Skin tone / lightness / iris colour | class 5 | contradictory | — | — | **never score** | excluded |

A = defensible scoring family; B = secondary or conditional; C = descriptive or very low weight.

### 17.2 Model design: holism and interactions
1. **Primary estimator: holistic and data-driven.** The evidence (Holzleitner 2019; Said & Todorov 2011; SCUT CNNs; Peterson 2022) shows multivariate face-space or appearance models clearly outperform sums of feature terms. Two requirements follow. Where licensing permits (see Team 15), the consensus estimate should come from an appearance model, e.g. an embedding plus regression trained on rated faces, calibrated to a declared reference rater population. It should be validated *out of sample* and *across capture conditions*.
2. **Transparent fallback or explanatory layer: a theory-driven multivariate model.** Use a small set of families — averageness, female femininity, adiposity (nonlinear), skin homogeneity (gated), and age-referenced youthfulness. Fit them jointly, not univariately, with nonlinear (saturating or inverted-U) terms and sex-specific coefficients. Expect at most ≈ .3–.4 in-sample R² for female faces and much less for male faces, and expect shrinkage out of sample. Label it as such.
3. **Interactions.** Do not assume additivity of local features. At minimum:
   - compute feature deviations *relative to the face's own configuration* (typicality in a joint shape space rather than per-ratio targets);
   - allow sex × feature interactions;
   - treat expression, makeup and hair as modifiers of measurement validity rather than as additive score components.
   Feature-level "strengths and weaknesses" should be phrased as *contributions estimated by the model* (e.g., SHAP-style attributions with uncertainty), not as distances from fixed ideals.
4. **Ideals to avoid as targets:** golden ratio, neoclassical canons, fixed canthal tilt, fixed lip ratio, fixed brow geometry, "high fWHR", buccal-corridor ideals. If shown at all, show them as *population percentiles* with the label "convention — not evidence-based".

### 17.3 What a 10-point estimate can honestly mean — the inter-rater ceiling

**Definition.** The only scientifically defensible target is the **expected mean rating of a defined reference panel**: e.g., young-adult raters of a stated culture, using a stated rating scale, judging a standardised neutral frontal photo. The displayed 1–10 value should be a monotone mapping of that consensus, ideally to a **percentile within a reference population of faces**. It is not an absolute property of the person.

**Ceiling calculations (derived).** Let *c* be the share of a single rater's (leniency-free) variance that is shared consensus. Evidence brackets *c* ≈ .30–.50:
- Holzleitner single-rater ICC .30;
- Hehman target / (target + interaction + residual) = .316/.868 ≈ .36;
- Germine 48 % agreement;
- Kramer-derived pairwise r ≈ .57 (heterogeneous celebrity set).

Two formulas follow, with standard assumptions: raters exchangeable, leniency removed, correlation computed across faces.
- Correlation of a *new individual rater* with the mean of N other raters: r = c / √(c + (1−c)/N).
- Reliability of an N-rater mean (Spearman–Brown): Nc / (1 + (N−1)c). The maximum correlation any model can have with that N-rater mean is the square root of this.

| *c* (shared share) | N = 1 | N = 5 | N = 10 | N = 30 | N = 60 | N → ∞ (= √c) | reliability of 60-rater mean | max r(model, 60-rater mean) |
|---|---|---|---|---|---|---|---|---|
| .30 | .30 | .45 | .49 | .53 | .54 | **.55** | .96 | .98 |
| .364 | .36 | .52 | .56 | .59 | .60 | **.60** | .97 | .99 |
| .50 | .50 | .65 | .67 | .70 | .70 | **.71** | .98 | .99 |

Check: with *c* = .30 and 32 raters, the predicted α is .93, exactly Holzleitner's reported α.

**What this means in practice.**
- A model can, in principle, predict a *panel* consensus very well. SCUT CNNs reach r ≈ .90 against a ceiling of ≈ .98–.99 with 60 raters.
- No model can predict what *a particular person* will think better than r ≈ **.55–.75** (higher end for heterogeneous face sets). Even a perfect consensus predictor explains only **30–50 %** of an individual's ratings.
- In units of the spread of consensus scores across faces, an individual rater's deviation from consensus has SD ≈ √((1−c)/c) ≈ **1.0–1.5**. This excludes leniency, which adds more (Hehman: total deviation SD ≈ 1.47 × the consensus SD when leniency is included). So if the displayed scale gives consensus scores an SD of about 1.5 points, a random individual's rating would typically fall within roughly ±3–4.5 points (95 %) of the consensus estimate.
- **Therefore:** present the number as "estimated average rating by [reference panel]". Always show the *panel-mean* interval and, separately, the *individual-rater* range. Never claim "you are a 7/10" as a fact about the person.

**Additional honesty constraints.**
- Within-person photo variability can exceed between-person variability (Jenkins 2011), so a single-photo score needs an image-to-image uncertainty band, estimated from multiple captures.
- Rater leniency and culture shift absolute levels (Kleisner 2023; Lee 2025: means below midpoint). The 10-point anchor must be fixed by percentile calibration, not by raw scale midpoints.
- Distributions can be non-normal (SCUT two-component mixtures). Map via empirical percentiles, not z-scores assuming normality.

### 17.4 Recommended uncertainty handling (aesthetic subjectivity kept separate from measurement error)
Report three components separately, then optionally combine them:
1. **Measurement uncertainty.** This covers landmark noise and pose, distance, lighting and expression effects on each metric. Estimate it by test–retest across video frames and repeat captures, by landmark bootstrap, and by pose-sensitivity analysis. It drives "assessable / not assessable" gating per feature, e.g., skin metrics on filtered selfies, or gonial angle from frontal views.
2. **Model uncertainty.** Use cross-validated prediction error of the consensus model, inflated for out-of-distribution inputs (age, ethnicity, image quality, makeup, occlusion relative to training data). Use conformal prediction or quantile models to give a calibrated panel-mean interval.
3. **Aesthetic subjectivity (inter-rater).** Derived from *c* (§17.3) and leniency. This interval does *not* shrink with better photos or better models — it is irreducible. Show it as "range in which most individual raters would fall".
- Optional fourth: **reference-population uncertainty.** Show how the estimate would shift under different rater cultures where data exist (cross-cultural group-mean r .5–.9, lower for unfamiliar ethnicities).
- Output wording: "Estimated panel average: 6.4 (likely range 5.8–7.0). Individual people would vary widely, roughly 3.5–9 for this face." Plus per-feature "assessable" flags.

### 17.5 Sex-specific considerations
- **Femininity:** score for female faces (saturating). **Masculinity:** do not score as "more is better" for male faces. The evidence is contradictory, and measured shape effects are null in the largest multi-country study.
- **Adiposity optimum differs:** female faces' chosen optimum BMI is ≈ 18–20, male faces' ≈ 22–24. Thinness preference is stronger for female faces and varies culturally.
- **Shape vs surface weight may differ by face sex** (disputed direction). Keep sex-specific model coefficients.
- **Expression:** smiling helps female sexual attractiveness more than male (context-dependent). Use neutral captures for scoring.
- **Grooming confounds:** makeup (mostly women) shifts skin, contrast, lip and brow metrics. Beards (men) hide jaw and chin and shift perceived age and dominance. Detect, flag and down-weight affected metrics.
- **Ageing:** attractiveness declines more steeply with age for female faces in age-diverse samples. Use age-band references.
- **Face-sex classification is itself a model decision.** For androgynous, trans or nonbinary users, let the user choose the reference (female, male, or both, showing both).
- **Rater sex:** male and female panels agree highly at the mean level (r .87–.99). Men rate slightly lower on average. Rater sex matters less than rater culture and individual taste.

### 17.6 Population, age and ethics
- All "typicality" metrics require a **sex-, age- and population-matched reference**. Pallett's optima equal the *population* mean, averageness preferences are experience-dependent, and canons and Phi fail across ethnicities. The reference should be explicit and user-visible. Avoid defaulting to a White-European norm (Holland 2008; Bronfman 2015).
- **Excluded from scoring:** skin tone or lightness, iris colour, ethnicity-linked features scored against another group's norm, and any "health" inference (class 5).
- **Recommendations module** (Team 10): evidence supports that modifiable factors such as expression, capture distance and makeup change ratings. Structural "ideals" are mostly unsupported. Advice should be framed accordingly.

### 17.7 Capture requirements implied by the science (for Team 6 / engine)
- Neutral expression, mouth closed, for structural metrics; a separate optional smile capture.
- Camera-to-face distance ≥ ~1–1.5 m equivalent; avoid wide-angle selfie distance (Bryan 2012; Třebický 2016; Ward 2018).
- Head pitch, yaw and roll near zero, verified by pose estimation. Pitch alters femininity, dominance, brow and jaw appearance (Burke & Sulikowski 2010; Witkower & Tracy 2019).
- Diffuse, even lighting; no beauty filters. A colour reference is required for any colour metric.
- Hair pulled back or masked; glasses removed; makeup state recorded.
- Multiple frames or captures, aggregated with a reported image-to-image spread.

### 17.8 Validation suggestions
- Validate the consensus model on held-out faces *and* held-out capture conditions (distance, lighting, phone). Report r, MAE and calibration of intervals.
- Report the ceiling alongside accuracy (§17.3), e.g. "r = .80 against a 60-rater mean whose split-half ceiling is .97".
- Test sex, age and ethnicity subgroups separately for bias.
- Use multiple rater cultures where licensable data exist.
- Re-estimate *c* on any dataset used: compute ICC and beholder-index-style decompositions, not Cronbach's α alone (Kramer 2018).

---

## 18. Gaps, limitations of this review, and items not verified
- **Not accessible or not verified:** Langlois 2000 numeric agreement coefficients; Hönekopp 2006 full text; Schmid 2008 (Cloudflare-blocked); Dixson & Brooks 2013 abstract; Cunningham 1986 abstract (eye size, neonate/maturity features); Kagian 2008 model r; Fink 2006 abstract; Stephen 2012 abstract.
- **Topics with thin peer-reviewed evidence located:** scleral show and upper-eyelid exposure (no usable effect sizes found); gonial angle and attractiveness (none located); Holdaway and other cephalometric soft-tissue analyses validated against attractiveness from photographs (not reviewed in depth); lighting-direction effects on attractiveness (left to Team 6); systematic evaluation of male "hunter eyes", "maxilla/forward growth" and similar community concepts (left to Team 1; no peer-reviewed support located here).
- **Population bias:** most evidence is from young, Western or East-Asian, university-based raters and faces. Male faces are under-studied relative to female faces in proportion and skin work.
- **Design bias:** much feature-specific evidence comes from single-model manipulations, which show direction and tolerance, not population importance. Manipulation studies inflate effects relative to natural variation (Jones & Jaeger 2019).
- **Recency:** a few 2025–2026 items (Wang 2026, Gao 2025, Lee 2025) are unreplicated.

---

## Appendix A. Key numbers at a glance (with provenance)
| Quantity | Value | Source (access) |
|---|---|---|
| Averageness–attractiveness, real faces | r .40 (CI .29–.51); best est. .37 | Rhodes 2006 (FT) |
| Measured vs rated averageness | r .09 vs .47 | Rhodes 2006 (FT) |
| Symmetry | r .25 (normal .23); bias-corrected 30–50 % lower; ≈ 0 in n > 100 | Rhodes 2006 (FT); Van Dongen 2011 (ABS) |
| Femininity (female) | r .64 (CI .51–.74); GM b .24 | Rhodes 2006 (FT); Kleisner 2023 (FT) |
| Masculinity (male) | r −.12 overall; +.35 normal; −.47 morphs; GM b −.03 | Rhodes 2006 (FT); Kleisner 2023 (FT) |
| Facial adiposity | r −.13 … −.59; perceived adiposity–BMI r .71 | de Jager 2018 (FT) |
| fWHR–attractiveness | r −.26 | Geniole 2015 (ABS) |
| Golden proportions | 16 % variance from 4/19 ratios | Kiekens 2008a (ABS) |
| Top-down vs face-space R² (women) | .34 vs .56 (combined .63) | Holzleitner 2019 (FT preprint) |
| Geometric RF test R² | −.01 | Jones & Jaeger 2019 (FT) |
| CNN vs geometry (SCUT) | r .90 vs .59–.73 | Liang 2018 (FT) |
| Single-rater ICC | .30 | Holzleitner 2019 (FT) |
| Target vs personal-taste variance | 31.6 % vs 34.1 % | Hehman 2017 (FT) |
| Random-pair agreement | 48 % vs 52 % disagreement | Germine 2015 (FT) |
| Cosmetics vs identity | 2 % vs 69 % (self); 25–33 % vs 43–45 % (professional) | Jones & Kramer 2015/2016 (FT 2016) |
| Ceiling: perfect consensus model vs one new rater | r ≈ .55–.75 (√c, c ≈ .30–.57) | derived (§17.3) |

## Appendix B. Index: report sections → `evidence.yaml` finding IDs
| Section | Finding IDs |
|---|---|
| §2 Agreement, private taste, scale use | AGREE-01, AGREE-02, AGREE-03, AGREE-04, SCALE-01 |
| §3 Averageness | AVG-01, AVG-02, AVG-03, AVG-04 |
| §4 Symmetry | SYM-01, SYM-02, SYM-03 |
| §5 Sexual dimorphism | DIM-01, DIM-02, DIM-03, DIM-04, DIM-05 |
| §6 Adiposity, fWHR | ADI-01, ADI-02, FWHR-01, FWHR-02 |
| §7 Skin, makeup | SKN-01, SKN-02, SKN-03, SKN-04, SKN-05, COS-01 |
| §8 Proportions | PROP-01, PROP-02, PROP-03, PROP-04 |
| §9 Regional features | EYE-01…EYE-06, BROW-01…BROW-03, LIP-01, LIP-02, NOSE-01, CHIN-01, JAW-01 |
| §10 Profile, dental | PROF-01, PROF-02, DENT-01, DENT-02, DENT-03 |
| §11 Expression, youth, hair | EXP-01, YOUTH-01, YOUTH-02, HAIR-01, HAIR-02, HAIR-03 |
| §12–13 Holism, models | HOL-01, MODEL-01, MODEL-02, PROP-04 |
| §14 Photographic factors | PHOTO-01, PHOTO-02, PHOTO-03 |
| §15 Health signalling | HEALTH-01, DIM-05 |
