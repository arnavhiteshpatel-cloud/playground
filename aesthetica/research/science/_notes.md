# Working notes (Team 2, science) — raw extraction log; REPORT.md is the synthesis
Legend: [FT]=full text read, [ABS]=abstract only.

## Foo, Simmons & Rhodes 2017 Sci Rep doi:10.1038/srep39731 [FT, PMC5290736]
- 101 Caucasian men, 80 Caucasian women (17–35 y), UWA; standardized photos (1.3 m, Nikon D7000, grey bg, hair back, neutral, no makeup, clean-shaven, ColorChecker).
- Opposite-sex MTurk raters (16–31 per trait), 9-pt scale. IMPORTANT: dimorphism, averageness (reverse-coded distinctiveness), symmetry, adiposity were RATED (perceived), not measured; colour measured (CIELab from 10 patches).
- Table 3 (multiple regression, controlling age), standardized beta / r [95% CI]. [Review correction 2026-12-02: Table 3's "r" is the effect-size r computed from t, i.e. a PARTIAL correlation, not the zero-order r. Zero-order correlations are in Table 1 (men below the diagonal, women above): men masculinity .30, averageness .33, symmetry .36, adiposity -.50, yellowness .23 (p=.02), lightness -.28 (p=.01); women femininity .87, averageness -.01, symmetry .57, adiposity -.58.]
  Men: dimorphism(masculinity) β .35, r .41 [.23,.56]; averageness β .28, r .37 [.19,.53]; symmetry β .30, r .39 [.21,.55]; adiposity β −.42, r −.50 [−.64,−.34].
  Women: femininity β .70, r .72 [.60,.81]; averageness β .05 ns, r .11; symmetry β .10 ns, r .17; adiposity β −.21, r −.35 [−.53,−.14]; adiposity² ns.
  Colour (separate model): yellowness men r .18 (p=.07), women r .10 ns; lightness, redness ns.
- Inter-rater reliability Cronbach α .74–.96 (male ratings of female averageness α .53).
- Caveat: perceived trait ratings share halo with attractiveness -> inflated vs measured traits.

## Jones & Jaeger 2019 Symmetry 11:279 doi:10.3390/sym11020279 [FT, MDPI PDF]
- Stimuli: 109 young women (M age 20.5) photographed, 160 landmarks (JPsychomorph). Raters: social-media samples ~30–35 per task (mixed sex).
- Cites Rhodes 2006 meta-analysis: symmetry "mean effect size r of 0.25", smallest of the three.
- Study 1 (2AFC manipulated vs natural): symmetrised chosen 53% (d=0.30); averaged chosen 67% (d=1.45); masculinised chosen less (d≈1.00); feminised chosen LESS than natural (M=.46, d=0.34). Mixed model b: sym .12, avg .79, masc −.38, fem −.18.
- Study 2 (ratings, 7-pt, each identity seen once in one version): symmetry d=0.07 ns; averageness 3.50 vs 3.10 d=0.88; femininity d=0.11 ns; masculinised 3.15 vs 3.51 d=0.78. Mixed model averageness b=.39 (<0.5 point on 7-pt scale), masc −.30.
- Study 3: random forest on geometric shape+texture averageness/dimorphism/symmetry of natural faces: cross-validated test R² mean −0.01 (SD .17) vs train R² .31; test RMSE .77 (7-pt). Importance: shape > texture; averageness > dimorphism > symmetry; shape symmetry ~uninformative.
- Message: the classic "big three" explain far less variance in natural faces than manipulation studies imply.

## Rhodes 2006 Annu Rev Psychol doi:10.1146/annurev.psych.57.102904.190208 [ABS; meta-analysis numbers only via secondary sources]
- Meta-analyses: averageness, symmetry, sexual dimorphism attractive in both sexes and across cultures. Jones & Jaeger 2019 report symmetry mean r = .25 from this meta-analysis (smallest). Need other values from secondary sources.

## Said & Todorov 2011 Psych Sci doi:10.1177/0956797611419169 [ABS + values via Holzleitner 2019 preprint]
- Face-space regression (synthetic FaceGen faces): per Holzleitner: female R² top-down (averageness+dimorphism) .37 vs face-space .62; male top-down .04 vs face-space .71.

## Holzleitner et al. 2019 JEP:HPP doi:10.1037/xhp0000685 [FT of PsyArXiv preprint doi:10.31234/osf.io/vhc5k]
- 594 young adult women (Glasgow students, mean 21.5 y), makeup removed, standardized diffuse lighting, fixed camera distance, Nikon D300S 60mm, colour calibrated; masked so hair/clothing invisible.
- Rated 1–7 by 16 men + 16 women. Single-rater ICC = 0.30 [0.21, 0.43]; Cronbach α of mean = .93; male vs female rater means r = .87.
- Simulation from 2513 raters x 102 faces: >99% of samples of 15 raters gave α > .8. Mean ratings stable after ~28 raters (citing Hehman et al. 2018).
- 10x10 CV RMSE: top-down combined (asymmetry, averageness, dimorphism, BMI, sparseness) .47; face-space (shape+colour PCs) .46; univariate theory models worse.
- Full-sample: combined 62.7% variance; top-down 34.4% (7.2% unique); face-space 55.6% (28.4% unique). Retained PCs: 4 shape, 10 colour => colour/reflectance information matters a lot.

## Kleisner et al. 2023 Evol Hum Behav doi:10.1016/j.evolhumbehav.2023.10.001 [FT accepted manuscript, Stirling repository]
- 1550 faces, 10 countries (Brazil, Cameroon, Czechia, Colombia, India, Namibia, Romania, Turkey, UK, Vietnam); rated 1–7 by opposite-sex raters of own culture; 72 manual landmarks, GM (Procrustes).
- Distinctiveness (Procrustes distance to population mean) negatively predicts attractiveness in both sexes, stable across all populations (largest slope SD across nations 0.1).
- Asymmetry: raw correlation with attractiveness near zero; no effect once distinctiveness modelled (asym–distinct r .29 women/.27 men).
- Sex-typicality: women b = 0.24 [89% CI .16,.32] (standardized), men b = −0.03 [−.10,.05] (null).
- BMI (1106 faces, 8 countries): women b = −0.18 [−.29,−.08] except African samples; Namibian men higher BMI -> more attractive (b .24).
- Variance explained 33% (incl. nation intercepts); with BMI+height 42%.
- Individual-rating ordered-logit: SD target 11.75 ≈ SD rater 12.24 (log-odds scale) -> rater leniency as large as target differences; between-sample intercepts smaller.
- Culture shifts rating level (intercepts) more than feature slopes.

## Lee, Li, Rafiee, Jones, Shiramizu 2025 Sci Rep 15:5498 doi:10.1038/s41598-025-86974-0 [FT]
- 50 white men + 50 white women (mean age 24; open-access database), neutral, front-on; rated 1–7 by 200 men + 200 women online (α .99).
- Mean ratings 2.64 (men) / 2.71 (women) on scale where 4 = "average" -> rating-scale anchoring: lab faces rated BELOW midpoint.
- Linear mixed model, z-scored predictors: distinctiveness negative (both sexes); femininity positive for women (dimorphism estimate −0.543 SE .143 on 7-pt where higher = more masculine); male masculinity null (−0.013 SE .138); asymmetry ns.
- Replicates Kleisner 2023 pattern.

## Pallett, Link & Lee 2010 Vision Res doi:10.1016/j.visres.2009.11.003 [FT via PMC2814183 author manuscript]
- 4 paired-comparison expts; raters 20–42 UCSD students per expt (mostly female); stimuli = 10 Caucasian female faces, Photoshop-altered eye–mouth distance / interpupillary distance (±10–50%).
- Length ratio = eye-to-mouth vertical distance / face length (HAIRLINE to chin): optimum .36 (= mean of 40 Caucasian female faces, M .36 SD .017). Exp1 quadratic fit R² .83 on Thurstonian scores (within-face manipulations).
- Width ratio = interpupillary distance / face width (between inner edges of ears): optimum .46 (= average).
- Inverted-U around the population average; optimum constant across faces with different features; "new golden ratios match those of an average face". Explicitly notes little support for 1.618.
- Limits: female Caucasian faces only, few raters, synthetic manipulations of a single feature; hairline landmark depends on hairstyle.

## Kiekens et al. 2008a AJODO doi:10.1016/j.ajodo.2006.10.041 [ABS] — golden proportions
- 64 white adolescents' photos rated by 76 adult laypeople (VAS 0–100). 19 putative golden proportions (Ricketts). Only 4/19 deviations correlated negatively with VAS; together 16% variance; "too small to be of clinical importance".
## Kiekens et al. 2008b AJODO doi:10.1016/j.ajodo.2007.07.013 [ABS] — "ideal" ratios & angles
- Same sample; 27 ideal frontal ratios + 26 profile angles from literature; only 2 ratios + 3 angles correlated; together 28.7% variance.

## Farkas et al. 1985 PRS doi:10.1097/00006534-198503000-00005 [ABS] — neoclassical canons
- 153 young adult N. American Caucasians (+ children). Most valid canons were horizontal: interorbital width = nose width in 40%; nose width = 1/4 face width in 37%. Vertical profile thirds: equality of no more than two parts. Canons "do not represent the average facial proportions".

## Kramer, Mileva & Ritchie 2018 PLoS One doi:10.1371/journal.pone.0202655 [FT PMC6097668]
- 200 White celebrity images (Google; 100 familiar/100 unfamiliar), 10 raters/trait (York undergrads, 53/60 women), 1–7 scale, each rated twice.
- Attractiveness (unfamiliar): Cronbach α of mean (10 raters) .93; individual test–retest r .78 (upper bound on inter-rater agreement).
  Derived (Spearman–Brown inversion, my calc): α .93 with k=10 => mean pairwise inter-rater r ≈ .57.
- Hönekopp beholder index bi1 (share of stable variance that is PRIVATE taste) for attractiveness: Kramer .31; Hönekopp 2006 Exp1 .49; Bronstad & Russell 2007 .41; Leder et al. 2016 .36.
- Cronbach α is inflated by rater count: inter-rater r .10 with 80 raters gives α .90 (Hönekopp).
- Cites Hehman et al. 2017 multilevel: shared and private tastes contribute ~equally to attractiveness judgments.

## Germine et al. 2015 Curr Biol doi:10.1016/j.cub.2015.08.048 [FT PMC4629915 author manuscript]
- 547 MZ + 214 DZ same-sex twin pairs (recruited via the Australian Twin Registry, mean age ~45; tested on the web via TestMyBrain) + 660 singletons, 200 faces (102 female, 98 male); lab sample (n=31) means r .96 with web.
- Mean ratings by male vs female raters r = .99 for both female and male faces (consensus at the AVERAGE level is near-perfect).
- Two random participants: on average 48% agreement vs 52% disagreement in face preferences (after removing self-inconsistency) -> stable private taste ≈ shared taste.
- Individual-preference (IP) score: split-half .88, test-retest .75; IP variance: A 22%, C 0%, E 78% (unshared environment) -> idiosyncratic taste is learned/experiential, not familial.

## Hehman, Sutherland, Flake & Slepian 2017 JPSP doi:10.1037/pspa0000090 [FT, author PDF columbia.edu]
- ~700k ratings; Analysis 2: 664,321 ratings, 6,985 participants, 3,069 stimuli; "youthful/attractive" dimension (attractive, healthy, youthful).
- Analysis 2 (no repeated ratings): youthful/attractive perceiver-ICC .279 (highest of 3 dims), target-ICC .165.
- Analysis 3 (repeated ratings, neutral faces, separates P×T from error): youthful/attractive target 31.6%, Perceiver×Target interaction ("personal taste") 34.1%, residual (inconsistency) 21.1%; => perceiver main effect (leniency) ≈ 13.2% (derived by subtraction).
- Conclusion: attractiveness equally due to shared face properties and idiosyncratic perceiver×face interactions; perceiver leniency non-trivial.

## Leder et al. 2016 Front Hum Neurosci doi:10.3389/fnhum.2016.00155 [ABS]
- 95 women rated 100 faces & 100 abstract artworks; private taste 40% for faces vs 75% for abstract art.
## Vessel et al. 2018 Cognition doi:10.1016/j.cognition.2018.06.009 [ABS]
- Faces & landscapes show high shared taste vs architecture/art (no numbers in abstract).
## Bronstad & Russell 2007 Perception doi:10.1068/p5793 [ABS]: spouses/siblings/friends agree more than strangers -> socially organized preferences (bi .41 per Kramer 2018).
## Hönekopp 2006 JEP:HPP doi:10.1037/0096-1523.32.2.199 [ABS; numbers via Kramer 2018]
- private taste ≈ shared taste; bi .49 (Exp 1); α .95 can coexist with 50/50 split.
## Cunningham et al. 1995 JPSP doi:10.1037/0022-3514.68.2.261 [ABS]
- Asian, Hispanic, White raters of Asian/Hispanic/Black/White women: mean between-group r = .93; Taiwanese vs others mean r .91; Black vs White US men rating Black women's faces r .94 (bodies differed). These are correlations of GROUP MEANS (high reliability by aggregation), not individual agreement.

## Coetzee, Greeff, Stephen & Perrett 2014 PLoS One doi:10.1371/journal.pone.0099629 [FT PMC4079334]
- White Scottish vs Black South African student raters; 179 faces (83 Scottish, 96 African). Within-group α > .92; mean ratings normally distributed.
- Cross-cultural agreement of group means: all faces r .623; Scottish faces r .747 (female .791, male .696); African faces r .487 (female .534, male .365). Agreement depends on familiarity with target ethnicity; African raters relied more on colour cues for African female faces, Scottish raters on shape.

## Rhodes 2006 Annu Rev Psychol 57:199–226 [FT, author-hosted copy at homepages.uc.edu] — META-ANALYSES (effect size r, computed on Zr)
Table 1 (all faces / normal faces only):
- Averageness: all r .52 (SD .41, 95% CI .42–.61, 45 face samples); normal faces .40 (CI .29–.51, 27 samples); manipulated .67.
  * measured averageness r .09 (N=5) vs rated .47 (N=22) — MEASUREMENT studies much weaker.
  * nonindependent indices inflate (.73 vs .47). Best estimate (independent indices, real faces): r .37 (95% CI .24–.49, N=23).
  * male faces .57, female .41 (ns); opposite-sex raters .30 vs combined .61. Western = non-Western (.59 vs .59). Little publication bias.
- Symmetry: all r .25 (CI .16–.33, 63 samples); normal faces .23 (CI .17–.30, 42 samples). Rated .30 vs measured .19 (ns). Female .17, male .26. Western .32, non-Western .11. Possible publication bias for symmetric blends.
  * Notes most "FA" measures include directional asymmetry; few studies show repeatability.
- Femininity (female faces): r .64 (CI .51–.74, 18 samples); normal .64, manipulated .64; independent .58 vs nonindependent .82. Western .73, non-Western .57.
- Masculinity (male faces): all −.12 (CI −.35–.14, 22 samples) — heterogeneous: normal faces +.35 (CI .23–.45, N=10) vs sex-continuum manipulations −.47 (N=12). Possible publication bias (normal faces). Possible curvilinear (moderate masculinity optimal; Cunningham 1990).
- Ratings of attractiveness correlate .97 with desirability to date and .93 to marry (Cunningham et al. 1990).
- Rhodes notes composites/averaging smooth skin; measurement methods "poor, capturing only a limited part of a face's structure and nothing of its fattiness or skin quality".

## Facial adiposity
- Coetzee, Perrett & Stephen 2009 Perception doi:10.1068/p6423 [ABS]: perceived facial adiposity predicts perceived health & attractiveness; linked to cardiovascular health & reported infections. (de Jager table: n=84, curvilinear R² .186 for attractiveness, .263 for health.)
- Coetzee et al. 2010 Perception doi:10.1068/p6560 [ABS]: 2D measurable cues to BMI = width-to-height ratio, perimeter-to-area ratio, cheek-to-jaw-width ratio (all in males; WHR & CJWR in females); observers use them. Caucasian & African samples.
- de Jager, Coetzee & Coetzee 2018 Front Psychol doi:10.3389/fpsyg.2018.02562 [FT PMC6308207] review + meta-analysis: perceived facial adiposity vs BMI/%fat summary r = 0.71 (n = 458).
  Table 1 attractiveness: Coetzee 2012 r −.216 (45 F); Rantala 2013 r −.481 (52 F); Fisher 2013 r −.14 (M), −.19 (F); Fisher 2014a −.16/−.13; Han 2016 r −.59 (96 F); Foo 2017 −.50 (M), −.58 (F) [review 2026-12-02: no discrepancy — −.58 is Foo's zero-order r (Table 1); −.35 in Foo's Table 3 is a partial r]; Windhager 2018 curvilinear R² .22–.46 by rater age/sex.
  Optimal BMI chosen in interactive transforms: female faces 19.76 (female raters)/20.01 (male raters) [Coetzee 2011]; 18.19 F / 22.46 M [Re & Perrett 2014]; 19.11 F / 23.79 M [Re & Rule 2016] -> inverted U with optimum near low-normal BMI; men's optimum higher.
  JND: BMI changes ~1.3 (M) / 1.6 (F) kg/m² detectable from face (Re et al. 2013); 1.33 (Re & Rule 2016).
  Cultural moderation: rural Malaysia/El Salvador & no-internet groups prefer higher adiposity in FEMALE faces (d .69–.97), not male.
- Re & Perrett 2014 QJEP doi:10.1080/17470218.2013.825635 [ABS]: attractiveness optimum thinner than leadership optimum.
- Coetzee et al. 2011 Body Image doi:10.1016/j.bodyim.2010.12.003 [ABS]: women choose lower adiposity for attractiveness than for health in female faces.
- Kleisner 2023: BMI b −.18 women (not African samples); Namibian men +.

## Skin / surface cues
- Fink, Grammer & Thornhill 2001 J Comp Psychol doi:10.1037/0735-7036.115.1.92 [ABS]: co-occurrence-matrix skin texture homogeneity of female faces correlates positively with male raters' attractiveness; darker (not lighter) skin rated most attractive in their sample.
- Matts, Fink, Grammer & Burquest 2007 J Am Acad Dermatol doi:10.1016/j.jaad.2007.07.040 [ABS]: 170 female cheek-skin images (11–76 y), 353 raters; colour homogeneity (melanin/haemoglobin distribution) correlates with attractiveness, health, youthfulness (all r > .40). Cropped skin only; female only.
- Fink, Grammer & Matts 2006 Evol Hum Behav doi:10.1016/j.evolhumbehav.2006.08.007 [no abstract retrieved; title only] — skin colour distribution & age/attractiveness/health in female faces.
- Jones, Little, Burt & Perrett 2004 Perception doi:10.1068/p3463 [ABS]: apparent health of cheek skin patches correlates with male facial attractiveness; skin health cue affects attractiveness independent of shape (computer graphics).
## Cosmetics
- Jones & Kramer 2016 PLoS One doi:10.1371/journal.pone.0164218 [FT PMC5058481]: η² (share of total variance): Study 1 (33 YouTube models, professional makeup) identity .45 vs cosmetics .33, cosmetics×identity .14; Study 2 (45 supermodels) identity .43 vs cosmetics .25, interaction .23. More attractive models gained less (r −.53/−.48). Men rate lower than women (η² .02–.04).
- Jones & Kramer 2015 Perception 44:79–86 doi:10.1068/p7904 [values via 2016 paper]: self-applied cosmetics on students explained 2% of variance vs identity 69%.
- Stephen, Law Smith, Stirrat & Perrett 2009 Int J Primatol doi:10.1007/s10764-009-9380-z [ABS]: participants manipulating Caucasian faces increase redness, yellowness and lightness to look healthy.
- Stephen, Coetzee, Law Smith & Perrett 2009 PLoS One doi:10.1371/journal.pone.0005083 [ABS]: increased oxygenated blood colour to optimise healthy appearance.
- Lefevre & Perrett 2015 QJEP doi:10.1080/17470218.2014.944194 [ABS]: carotenoid > melanin colouration (matched), stronger for female faces.
- Russell 2009 Perception doi:10.1068/p6331 [ABS]: female faces have greater luminance contrast between eyes/lips and surrounding skin; contrast increases perceived femininity; cosmetics increase it.
- Porcheron, Mauger & Russell 2013 PLoS One doi:10.1371/journal.pone.0057985 [ABS]: facial contrast declines with age (Caucasian women) and cues perceived age; higher contrast -> look younger.
- Fink, Bunse, Matts & D'Emiliano 2012 Int J Cosmet Sci doi:10.1111/j.1468-2494.2012.00724.x [ABS]: 160 British Caucasian men 10–70 y; 301 raters; cheek-skin-only ratings predict whole-face age/health/attractiveness ratings.
- Foo 2017 natural variation: skin colour did NOT significantly predict attractiveness (yellowness r .18 men p=.07; .10 women).
- CAUTION for engine: colour cues are manipulation-robust but weak in natural variation, need colour-calibrated capture (ColorChecker in all these studies); skin lightness preferences are culturally loaded -> do NOT score skin tone.

## FWHR
- Geniole et al. 2015 PLoS One doi:10.1371/journal.pone.0132726 [ABS; OA PMC4504483] meta-analyses: sex difference d = .11 (n=10,853); FWHR–perceived masculinity in men r .35; FWHR–BMI r .31 (n=2,506); threat behaviour r .16; perceived threat r .46; perceived dominance r .20; perceived ATTRACTIVENESS r = −.26 (721 faces, 335 observers), esp. when women judge.
- Kramer, Jones & Ward 2012 PLoS One doi:10.1371/journal.pone.0042705 [ABS]: no FWHR sexual dimorphism in White European faces (2D, 3D, anthropometry agree); FWHR–BMI link both sexes.
- Kramer 2017 Evol Hum Behav doi:10.1016/j.evolhumbehav.2016.12.002 [ABS] meta: little evidence FWHR is sexually dimorphic in faces (except possibly East Asians).
- Valentine et al. 2014 Psych Sci doi:10.1177/0956797613511823 [ABS]: speed dating; men's fWHR associated with perceived dominance, second-date choice, short-term (not long-term) attractiveness.
- Kosinski 2017 Psych Sci doi:10.1177/0956797617716929 [ABS]: n = 137,163; fWHR not substantially linked to 55 self-report behaviour scales.
=> FWHR: confounded with BMI/adiposity and head pitch/camera distance; not reliably dimorphic; small negative association with rated attractiveness; describe only.

## Photographic factors
- Bryan, Perona & Adolphs 2012 PLoS One doi:10.1371/journal.pone.0045301 [FT partial PMC3448657]: 18 White men photographed simultaneously at 45 cm vs 135 cm (half-silvered mirror; identical expression). Near (45 cm) photos -> lower trust-game investment and lower trustworthiness, competence, ATTRACTIVENESS ratings; replicated across several expts (N up to 253), controlling image size/expression/lighting; not explained by fWHR or explicit distance knowledge. Warping far images to near proportions reproduced effect (Exp 2).
- Třebický, Fialová, Kleisner & Havlíček 2016 PLoS One doi:10.1371/journal.pone.0149313 [ABS]: 45 people photographed at 50/85/105 mm (standardized); 369 raters 3AFC: 50 mm images rated less attractive, less sex-typical, less dominant; shorter focal length -> smaller fWHR; GMM shape changed significantly.
- Ward, Ward, Fried & Paskhover 2018 JAMA Facial Plast Surg doi:10.1001/jamafacial.2018.0009 [ABS only]: mathematical model; selfie-distance photos increase perceived nasal size.
- Jenkins, White, Van Montfort & Burton 2011 Cognition doi:10.1016/j.cognition.2011.08.001 [ABS]: Exp 4: within-person variability in attractiveness across ambient photos EXCEEDED between-person variability.
- Todorov & Porter 2014 Psych Sci doi:10.1177/0956797614532474 [ABS]: within-individual image variance comparable to or exceeding between-individual variance for social judgments; image choice context-dependent.
=> Engine must treat a single photo's score as a sample from a distribution; aggregate over multiple captures/frames; enforce capture protocol (distance ≥ ~1–1.5 m equivalent, neutral pose).
- Witkower & Tracy 2019 Psych Sci doi:10.1177/0956797619838762 [ABS]: 5 studies N=1,517: downward head tilt with forward gaze increases perceived dominance via illusory lowered/V-shaped brows ("action-unit imposter"). Replicated in Mayangna (Nicaragua) — Witkower et al. 2022 Sci Rep doi:10.1038/s41598-021-04370-w [ABS].
- Torrance et al. 2020 Perception doi:10.1177/0301006619898589 [ABS of preprint]: head tilt influences trustworthiness and dominance judgments.
- Main, DeBruine, Little & Jones 2010 Perception doi:10.1068/p6503 [ABS]: front views preferred over 3/4 views only for happy, attractive faces — head orientation interacts with expression and attractiveness.
=> pitch/yaw alter apparent geometry (brow, jaw, lower-face proportions) and judgments: engine must gate on pose (|pitch|,|yaw| small) and report pose as a measurement-reliability modifier.

## Expression
- Golle, Mast & Lobmaier 2014 Cogn Emot doi:10.1080/02699931.2013.817383 [ABS]: morphs varying attractiveness × happiness; smile intensity strongly influences attractiveness choices; "a happy facial expression could even compensate for relative unattractiveness"; attractiveness also biases happiness judgments.
- Tracy & Beall 2011 Emotion doi:10.1037/a0022902 [ABS]: N = 1,041; happiness most sexually attractive female expression but one of least attractive male; pride most attractive male expression. (sexual attraction, not general attractiveness)
- Morrison, Morris & Bard 2013 J Nonverbal Behav doi:10.1007/s10919-013-0145-1 [no abstract; summary via Jones & Jaeger 2019]: 30 faces × 7 expressions; variance due to expression < variance due to identity.
- Burke & Sulikowski 2010 Evol Psychol PMC10426831 [ABS]: pitch manipulation — female faces tilted up look less feminine/attractive, tilted down more; male up = more masculine.
=> Expression is a large within-person modifier; engine should require/standardize neutral expression for structural scoring and report expression separately.

## Eye region
- Rhee, Woo & Kwon 2012 Aesthetic Plast Surg doi:10.1007/s00266-012-9937-7 [ABS]: SEVEN composite faces (average vs attractive composites per ethnicity), photogrammetry, no inferential stats reported in abstract. Attractive Asian composites had LESS steep palpebral slant than average Asian; attractive Caucasian & African composites had STEEPER slant. Across groups attractive composites had wide-set eyes and LOWER brow position. => canthal-tilt "ideal" is ethnicity-dependent and rests on very weak evidence (n=7 composites; attractive composites are themselves feminine/young).
- Bashour & Geist 2007 Ophthal Plast Reconstr Surg doi:10.1097/iop.0b013e31802dd7dc [ABS]: female faces with Photoshop-accentuated medial canthal tilt preferred 93% of time in forced choice (n raters/faces not in abstract; single lab; manipulation exaggerates; unreplicated).
- Naran et al. 2018 J Craniofac Surg doi:10.1097/scs.0000000000004072 [ABS]: 16 female faces edited hypo/hyperteloric; 490 MTurk raters; +10% intercanthal distance -> more attractive, submissive, friendly. Contrast Pallett 2010 (average interpupillary/face-width .46 optimal, inverted U).
- Wang et al. 2026 JPRAS doi:10.1016/j.bjps.2026.09.005 [ABS]: 3,517 Asian SCUT-FBP5500 faces; AI-derived scores (sensitivity with human scores): higher scores associated with smaller brow-to-lid distance & intercanthal distance, larger canthal tilt, eyelid height; cross-sectional, AI-score outcome, East-Asian only.
- Peshek et al. 2011 Evol Psychol doi:10.1177/147470491100900201 [ABS]: faces with dark distinct limbal ring rated more attractive than identical faces without (both sexes, upright and inverted -> local feature). Brown & Sacco 2018 PSPB doi:10.1177/0146167217733072 [ABS]: limbal ring faces rated healthier; short-term mating preference. Small lab manipulation studies; limbal ring not reliably measurable from ordinary photos (resolution, iris colour, lighting).
- Gründl et al. 2012 Aesthetic Plast Surg doi:10.1007/s00266-011-9793-x [ABS]: eye-region images of 60 women 15–65 y, 80 raters: NO correlation between iris colour and attractiveness; larger pupil & whiter sclera -> younger and more attractive; strong inverse correlation of eye-area attractiveness with age.

## Eyebrows
- Ding 2021 Aesthetic Plast Surg doi:10.1007/s00266-020-01920-x [ABS]: narrative review, Level of Evidence V; "ideal brow" concept traced to make-up artist Westmore (1970s), evolves with cultural trends; guidelines based on author's opinion.
- Yalçınkaya et al. 2016 Eur Arch ORL doi:10.1007/s00405-014-3356-0 [ABS]: describes canonical ideal (brow starts above ala/inner canthus, ends on ala–lateral canthus line, apex above lateral limbus; above orbital rim in women, at rim in men) — prescriptive, not tested against ratings.
=> Classical "ideal eyebrow" geometry = professional/community convention (class 4), not empirically validated. Rhee 2012 composites: attractive faces had lower brow position (all ethnicities); Wang 2026 AI-score study: smaller brow-to-lid distance with higher scores. Brow height is dimorphic (lower in men) and changes with expression/head pitch (Witkower & Tracy).
- Feser et al. 2007 Aesthetic Plast Surg doi:10.1007/s00266-006-0149-x [ABS]: 7 female portraits × 3 morphed brow variants; 357 raters aged 12–85: under-30s preferred lower brows (max height lateral third), rejected arched; over-50s the opposite -> "not one single beauty ideal for eyebrows"; rater-age (cohort/fashion) dependent.
- Mogilski & Welling 2018 Front Psychol doi:10.3389/fpsyg.2018.02428 [ABS, OA PMC6290027]: conjoint ranking, N = 922; for attractiveness, eyebrow thickness and jawbone prominence more salient than cheekbones and eye size; masculine jaw more attractive in male than female faces (feminine jaw in female faces); thicker brows marginally more attractive in female faces; effects small-to-moderate.

## Lips
- Popenko et al. 2017 JAMA Facial Plast Surg doi:10.1001/jamafacial.2016.2049 [FT key points, PMC5543334]: synthetic morphs of 20 white women 18–25; phase 1 ranking by 150, phase 2 by 428. Most attractive: +53.5% total lip surface area vs baseline; upper:lower lip ratio 1:2 (2:1 least attractive); lip area ≈ 9.6% of lower face third. Female, white, morph-based, ranking (relative), single lab.
- Heidekrueger et al. 2017 Aesthet Surg J doi:10.1093/asj/sjw168 [ABS]: 1,011 respondents, 35 countries (14% response), interactive lip fullness on one model: preferences differ by country, ethnicity, profession (Asian-practising/non-Caucasian surgeons prefer larger lips; Asian laypeople smallest).
- Stephen & McKeegan 2010 Perception doi:10.1068/p6730 [ABS]: participants increase lip redness contrast to enhance femininity/attractiveness of female faces; lightness contrast increased attractiveness of both sexes.
- Fuller lips are a feminine trait (Rhodes 2006 citing Johnston & Franklin 1993: computer-generated beautiful female faces have fuller lips, smaller chins).

## Chin / mandible (profile)
- Naini, Donaldson, McDonald & Cobourne 2012 Int J Oral Maxillofac Surg doi:10.1016/j.ijom.2012.01.012 [ABS]: idealized profile silhouette; chin altered 2 mm steps −24 to +12 mm; rated (7-pt) by orthognathic patients, clinicians, laypeople. Ideal: soft-tissue pogonion on/just behind true vertical through subnasale; ±4 mm essentially unnoticeable; surgery desired for protrusion > 6 mm, retrusion > 10 mm; inverted-U, all groups same direction.
- Modarai, Donaldson & Naini 2013 Angle Orthod doi:10.2319/122912-974.1 [ABS]: 100 laypeople + 30 orthodontists; chin protrusion less attractive than retrusion; lower-lip position modifies chin perception (feature interaction).
- Rezaei et al. 2021 J Orthod doi:10.1177/1465312520981985 [ABS]: one female profile; 72 raters: normal/small nose and chin within ±2 mm rated attractive.

## Dental / smile aesthetics
- Kokich, Kiyak & Shapiro 1999 J Esthet Dent doi:10.1111/j.1708-8240.1999.tb00414.x [ABS]: altered smile photos, 3 rater groups: lay people could not detect even a 4 mm maxillary midline deviation; all groups detected 2 mm incisor crown angulation; lay people detected incisal plane cant only at 3 mm, lateral incisor narrowing at 4 mm; gingiva-to-lip distance noticeably unattractive to lay people at 4 mm (orthodontists 2 mm).
- Janson et al. 2011 Angle Orthod doi:10.2319/040710-195.1 [ABS] systematic review (20 studies): midline deviation up to 2.2 mm acceptable; axial midline angulation 10° very apparent; with REAL smiles, buccal corridor size and smile arc alone do not seem to affect smile attractiveness; extraction vs non-extraction no predictable effect.
- Cheng et al. 2016 J Dent Sci doi:10.1016/j.jds.2016.04.003 [ABS] meta-analysis of 6 studies: extraction does not affect smile esthetics or buccal corridor ratio.
- Maleki et al. 2024 Dent J doi:10.3390/dj12060154 [ABS]: defines excessive gingival display as > 2 mm at maximum smile (clinical convention).
=> Dental details need a smiling capture, close-ups and resolution beyond ordinary selfies; lay perception thresholds are coarse (3–4 mm). Engine: descriptive only (gingival display, smile symmetry), not scored.

## Profile / soft-tissue cephalometric aesthetics
- Johnston, Hunt, Burden, Stevenson & Hepper 2005 Eur J Orthod doi:10.1093/ejo/cjh093 [ABS]: 102 students rated silhouettes varying SNB ±2.5–10°: normal SNB (78°) most attractive; attractiveness falls with divergence (inverted U); +5° (Class III) rated more attractive than −5° (Class II); ~74–78% would seek treatment at ±10°.
- Nomura et al. 2009 AJODO doi:10.1016/j.ajodo.2008.02.019 [ABS]: 4 panels × 30 lay judges (European American, Hispanic American, Japanese, African); silhouettes with lips −8 to +4 mm from Ricketts E-line. Preferred lip position: −2.58 (EA), −3.28 (HA), −3.45 (Japanese), −2.13 mm (African judges; more protrusive preferred). Judge and patient ethnicity/sex matter.
- Naini et al. 2021 AJODO doi:10.1016/j.ajodo.2020.02.012 [ABS]: male white silhouette, lips −16 to +4 mm from E-line; 75 patients, 75 lay, 35 clinicians: wide acceptable plateau; attractiveness drops only beyond −12/−14 mm or 0/+2 mm; relative lip prominence preferred over retrusion.
- Bronfman et al. 2015 Dental Press J Orthod doi:10.1590/2177-6709.20.6.043-051.oar [ABS] SR: Japanese norms differ (less convex, bilabial protrusion), yet preference for "white-like features" reported -> norms vs preferences diverge; cultural exposure.
- Iared et al. 2017 JADA doi:10.1016/j.adaj.2016.09.004 [ABS] SR: extraction vs non-extraction: no significant aesthetic outcome difference; initial lip protrusion moderates.
- Photo applicability: profile silhouettes/cephalometric angles need TRUE lateral photo in natural head position; ordinary frontal selfies cannot measure them; lens distortion & head pitch bias angles. E-line uses nose tip & chin — nose size changes reading.

## Computational prediction
- Eisenthal, Dror & Ruppin 2006 Neural Comput doi:10.1162/089976606774841602 [ABS]: trained predictor r = 0.65 with average human ratings (small datasets).
- Kagian et al. 2008 Vision Res doi:10.1016/j.visres.2007.11.007 [ABS]: automatic feature measurements, "human-level performance", "highly correlated with mean human ratings" (number not in abstract — commonly cited r ≈ .82 NOT verified here).
- Peterson, Uddenberg, Griffiths, Todorov & Suchow 2022 PNAS doi:10.1073/pnas.2115228119 [FT PMC9169911]: StyleGAN latent space + >1M judgments, 34 attributes, 1,000 faces; most attributes R² .5–.8, approaching split-half-reliability ceiling; attractive–smart r .01 and attractive–electable r .05 in their diverse set; attractiveness-specific R² in figure only.
- Jones, Schild & Jones 2021 Evol Hum Behav (preprint doi:10.31234/osf.io/2pkjm) [ABS]: manually vs automatically placed landmarks give highly correlated sexual dimorphism, distinctiveness, asymmetry, fWHR metrics; some metrics differ between White and East Asian faces with automatic landmarks.
- Liang, Lin, Jin, Xie & Li 2018 ICPR "SCUT-FBP5500" arXiv:1801.06345 [FT]: 5,500 frontal faces (Asian/Caucasian × male/female, ages vary), rated 1–5 by 60 volunteers aged 18–27 (recruited by SCUT team; Sec. III.C refers to them as "male and female Asian labelers"; faces aged 15–60); ~10% repeated for consistency check; 86 landmarks (ASM + manual).
  * Score distributions per subset fit by a mixture of TWO Gaussians (not a single normal); per-face rater SD mostly 0.6–0.7 on 1–5 scale.
  * Male vs female labeler correlations (Table III) ≈ .74–.80.
  * Geometric features + shallow regressors (5-fold): whole dataset PC .59 (LR) / .67 (GR); per subset PC .61–.73.
  * Deep CNNs on images: AlexNet PC .863, ResNet-18 .890, ResNeXt-50 .900 (avg over 5 folds), MAE .23, RMSE .30.
  => appearance (texture, hair, makeup, expression, image quality) adds substantial predictive power beyond landmark geometry; but labels reflect the consensus of 60 young raters.

## Holistic vs featural
- Abbas & Duchaine 2008 Perception doi:10.1068/p5984 [ABS]: composite paradigm: top halves judged more attractive when aligned with attractive bottom half; effect absent when misaligned or inverted -> attractiveness is processed holistically.
- Santos & Young 2011 QJEP doi:10.1080/17470218.2010.519779 [ABS]: informativeness of a region depends on whether it is shown alone or in whole-face context -> holistic.
- Saegusa & Watanabe 2016 JEP:HPP doi:10.1037/xhp0000149 [ABS]: eyes contribute most to whole-face attractiveness even at 20 ms; nose/mouth contributions increase with longer viewing; averted gaze lowers ratings.
- Gao et al. 2025 Behav Sci doi:10.3390/bs15020141 [ABS]: eyes most significant part-predictor of whole-face attractiveness; predictions from eyes/top half overestimate whole-face attractiveness.
- Bronstad, Langlois & Russell 2008 Perception doi:10.1068/p5805 [ABS]: PLS image-factor model and PCA-of-distances model both reproduce human ratings; image factors correspond to averageness and sexual dimorphism; symmetry unimportant, explicit symmetry measure uncorrelated with judgments.
- Lower-lip × chin interaction (Modarai 2013); cosmetics × identity interaction (Jones & Kramer 2016); head orientation × expression × attractiveness interaction (Main 2010); Pallett 2010: optimum ratio constant across faces (additive-ish for that dimension).

## Hair & facial hair
- Dixson & Vasey 2012 Behav Ecol doi:10.1093/beheco/arr214 [ABS]: NZ European & Samoan women did NOT rate bearded faces more attractive than clean-shaven; beards increase perceived age, status, aggressiveness.
- Dixson & Brooks 2013 Evol Hum Behav doi:10.1016/j.evolhumbehav.2013.02.003 — abstract not retrievable (publisher-elided); not used for numbers.
- Janif, Brooks & Dixson 2014 Biol Lett doi:10.1098/rsbl.2013.0958 [ABS]: negative frequency dependence — beards (heavy stubble/full) more attractive when rare; clean-shaven least attractive when common -> fashion/context dependent.
- Dixson et al. 2018 Horm Behav doi:10.1016/j.yhbeh.2017.11.006 [ABS]: women's beard preferences unrelated to cycle phase/hormones.
- Jach & Moroń 2020 Evol Psychol doi:10.1177/1474704920961728 [ABS]: women's preferences for men's facial hair ambiguous; men prefer more facial hair for themselves than for other men.
- Muscarella & Cunningham 1996 Ethol Sociobiol doi:10.1016/0162-3095(95)00130-1 [ABS/TLDR]: less cranial hair -> perceived older, more socially mature/appeasing, less attractive, less aggressive.
- Mannes 2012 Soc Psychol Personal Sci doi:10.1177/1948550612449490 [ABS]: shaved heads perceived more dominant, taller, stronger.
- Henss 2024 Qeios doi:10.32388/uykbf4 [ABS; non-peer-reviewed-style platform]: 13 bald men 30s–70s photographed bald vs with toupee: toupee d = 0.67 more attractive.
- Mesko & Bereczkei 2004 Hum Nat doi:10.1007/s12110-004-1008-6 [ABS]: long & medium hair increased women's attractiveness vs no visible hair; other styles no effect.
=> Hair/facial hair are large, modifiable, fashion- and frequency-dependent; most lab studies mask hair; engine should DESCRIBE and flag (and ideally mask hair for structural scoring), not score as fixed trait.

## Masculinity preference variability (male faces)
- Jones et al. 2018 Psych Sci doi:10.1177/0956797618760197 [ABS, OA PMC6099988]: N = 584 longitudinal: no compelling hormone-linked shifts; no OC effect; women generally preferred MASCULINIZED over feminized versions of men's faces (2AFC, manipulated), esp. for short-term.
- Gildersleeve, Haselton & Fales 2014 Psych Bull doi:10.1037/a0035438 [ABS]: meta-analysis (134 effects, 50 studies) supports cycle shifts for short-term attractiveness; vs Wood et al. 2014 Emotion Review doi:10.1177/1754073914523073 [ABS]: 58 reports, largely nonsupportive; shifts appear artifacts. -> DISPUTED; later large preregistered study (Jones 2018) null.
- Scott et al. 2014 PNAS doi:10.1073/pnas.1409643111 [ABS]: 12 populations varying in development: preferences for exaggerated sex-typical traits found only in highly developed/urban environments.
- Marcinkowska et al. 2014 Biol Lett doi:10.1098/rsbl.2013.0850 [ABS]: 1,972 men, 28 countries: all preferred feminized over masculinized female faces; strength varies; national health explains 50.4% of between-country variation (weakest Nepal, strongest Japan).
- Marcinkowska et al. 2019 Sci Rep doi:10.1038/s41598-019-39350-8 [ABS]: 4,483 women, 34 countries: masculinity preference stronger with higher sociosexuality, national health & HDI.
- Zaidi et al. 2019 PNAS doi:10.1073/pnas.1808659116 [ABS]: 3D, n = 1,233 European ancestry: facial masculinity correlates with height in both sexes; not with MHC heterozygosity -> not a condition-dependent immunocompetence ornament.
- Stephen et al. 2012 Evol Hum Behav doi:10.1016/j.evolhumbehav.2011.10.003 [title only; abstract not retrieved]: cross-cultural effects of colour but not morphological masculinity on male attractiveness.
- Rhodes 2006 meta: normal male faces masculinity r +.35 vs manipulated continua −.47; Foo 2017 rated masculinity r .41; Kleisner 2023 measured masculinity b −.03 (null), Lee 2025 null.
=> male masculinity: direction depends on method (rated vs measured vs manipulated), culture, context; treat as subjective/variable (class 3), describe only or low weight with wide uncertainty; possibly inverted U.

## Youthfulness / ageing
- Gunn et al. 2009 PLoS One doi:10.1371/journal.pone.0008021 [ABS]: 102 Danish female twin pairs (59–81) + 162 British women (45–75): skin wrinkling, hair greying and lip height independently associated with looking young/old for age; sun damage via wrinkles; much variance unexplained; subcutaneous tissue structure contributes.
- Coleman & Grover 2006 Aesthet Surg J doi:10.1016/j.asj.2005.09.012 [ABS]: ageing = skin texture change + volume loss/redistribution, bone resorption, decreased elasticity (review/expert).
- Kwart, Foulsham & Kingstone 2012 Perception doi:10.1068/p7136 [ABS]: 128 faces aged 20–89: younger faces rated more attractive; attractive faces judged younger than true age; eye region most fixated.
- Porcheron 2013 (facial contrast declines with age; cue to perceived age); Matts 2007 & Fink 2012 (skin colour homogeneity -> younger/more attractive); Gründl 2012 (whiter sclera, larger pupil -> younger).
- Hehman 2017: attractiveness loads with youthfulness and health on one "youthful-attractiveness" dimension.
- Kleisner 2023: female attractiveness declined with age in age-diverse samples.
=> Age is a major confound: any score must be age-referenced (compare to same-age/sex reference) or explicitly state that youthfulness is a component.

## Cross-cultural (additional)
- Zhan et al. 2021 Curr Biol doi:10.1016/j.cub.2021.03.013 [FT partial PMC8162177]: 40 Western European + 40 East Asian young men; reverse-correlation on generated 25-y female faces (same/other ethnicity) varying shape & complexion; individual models -> attractiveness distinct from averageness and sexual dimorphism in both cultures; features decompose into shared, culture-specific and individual components; first 3 PCs of individual models = 74% shape, 97% complexion variance.
- Ibáñez-Berganza, Amico & Loreto 2019 Sci Rep doi:10.1038/s41598-019-44655-9 [ABS]: participants "sculpt" preferred variant of a reference face in face space: different subjects prefer distinguishable regions -> essential subjectivity; strong correlations among pairs of facial distances (interdependence of features).
- Kočnar, Saribay & Kleisner 2019 PLoS One doi:10.1371/journal.pone.0225549 [ABS]: 120 Czech faces rated by 10 rater samples (6 European + Brazil, India, Cameroon, Namibia): more average and more FEMININE-shaped faces (both sexes) more attractive; FA no effect; agreement with Czech raters lower for low-HDI countries.
- Rhodes et al. 2005 Perception doi:10.1068/p5191 [ABS truncated]: attractiveness of own-, other-, mixed-race composites (averageness & familiarity).

## Golden ratio (additional)
- Rossetti, De Menezes, Rosati, Ferrario & Sforza 2013 Angle Orthod doi:10.2319/111812-883.1 [ABS]: 3D stereophotogrammetry, 400 young adults scored by jury; 60 extremes (15 very attractive/15 not, per sex): 9/10 ratios showed no effect of attractiveness; 7/10 ratios differ from 1.618; "Ratios between 3D facial distances were not related to attractiveness."
- Khoshab et al. 2022 Aesthet Surg J doi:10.1093/asj/sjab339 [ABS] systematic raw-data analysis (27 articles, 6 ethnic groups): significant inter-ethnic variation in canon & Phi measurements; "No ethnic/gender group showed consistent approximation of the 'ideal'".
- Londono et al. 2024 J Prosthet Dent doi:10.1016/j.prosdent.2022.04.026 [ABS] SR: abstract internally inconsistent (results sentence says no difference from golden proportion; conclusions say no association with facial evaluation scores and facial height proportions did not follow golden proportion) — treat with caution.
- Alam et al. 2015 PLoS One doi:10.1371/journal.pone.0142914 [ABS]: 286 Malaysian students; only 17.1% conformed to golden facial index; no association between golden ratio and (self-)evaluation score.
- Mantelakis et al. 2018 Maxillofac Plast Reconstr Surg doi:10.1186/s40902-018-0161-5 [ABS]: 40 professional Black models; only 1/12 ratios similar to golden proportion; no correlation with golden proportion.
- Zwahlen et al. 2022 Maxillofac Plast Reconstr Surg doi:10.1186/s40902-022-00358-2 [ABS]: 30 3D photos of HK Chinese rated by 161: most ideal parameters not correlated with attractiveness.
- Prokopakis et al. 2013 Rhinology doi:10.4193/rhino12.111 [ABS]: argumentative/opinion piece PROPOSING phi use; no empirical test.
- Ricketts 1982 Clin Plast Surg doi:10.1016/s0094-1298(20)31936-2: historical proponent (no abstract).

## Symmetry / averageness (additional)
- Van Dongen 2011 Ann Hum Biol doi:10.3109/03014460.2010.544676 [ABS] meta-analysis: substantial publication bias; correcting reduced effect sizes by 30–50%; among the few studies with n > 100, effect sizes nearly zero; associations stronger when asymmetry visible (direct perceptual effect). "literature likely overstates" asymmetry's importance.
- Scheib, Gangestad & Thornhill 1999 Proc R Soc B doi:10.1098/rspb.1999.0866 [ABS]: symmetry–attractiveness link persists with half-faces (symmetry cues removed); raters can't judge symmetry accurately; symmetry correlates with masculinity cues (cheekbones, longer lower face) -> symmetry is a correlate of other attractive traits.
- Komori, Kawamura & Ishihara 2009 Acta Psychol doi:10.1016/j.actpsy.2009.03.008 [ABS]: 96 Japanese faces, 114 raters, GPA: male faces both symmetry and averageness positive (equal); female faces only averageness; "these effects were not large".
- Apicella, Little & Marlowe 2007 Perception doi:10.1068/p5601 [ABS]: averageness preferred across cultures (Hadza and Westerners), except Hadza judging European faces -> preference depends on experience with that population's norm.
- Trujillo, Jankowitsch & Langlois 2014 Cogn Affect Behav Neurosci doi:10.3758/s13415-013-0230-2 [ABS]: averaged & attractive faces processed more fluently (faster categorization, smaller N170) — processing-fluency account.
- Rhodes et al. 2007 Perception doi:10.1068/p5712 [ABS]: symmetry's appeal largely explained by perceived health; averageness/dimorphism only partly.
- Bronstad et al. 2008: explicit symmetry measure uncorrelated with judgments.

## Nose / vertical proportions / dermatology (additional)
- Typical orthodontic/plastic-surgery manipulation studies (e.g., Jha 2024 doi:10.4103/jpbs.jpbs_529_23; Shoukat Ali 2021 doi:10.1016/j.ajodo.2020.04.030; Ali 2022 doi:10.1016/j.ajodo.2020.09.030; Seo 2021 doi:10.4041/kjod.2021.51.6.419; Agani Sabah 2026 doi:10.1007/s00056-026-00691-5) use ONE model (or one average profile), Photoshop increments, 60–180 raters: they establish tolerance ranges around a norm (inverted U / plateau), not population-level effect sizes. Seo 2021 intrarater ICC .629.
- Bui et al. 2015 Int Orthod doi:10.1016/j.ortho.2015.03.001 [ABS]: 226 students; teeth modification rated least attractive; frontal vs 3/4 view affects ratings.
- Ritvo et al. 2011 BioPsychoSocial Med doi:10.1186/1751-0759-5-11 [ABS]: n = 1,002; digitally added acne -> first thing noticed is skin (65% teens/75% adults); teens with acne judged shy, nerdy, stressed, lonely, unhealthy more often.

## Shape vs surface (reflectance)
- Nakamura & Watanabe 2019 R Soc Open Sci doi:10.1098/rsos.182189 [FT PMC6549996]: 400 computer-generated East-Asian faces, Japanese raters; data-driven model: larger eyes, smaller noses, brighter skin more attractive in both sexes ("general preference for femininity"). Correlation of shape+reflectance ratings with shape-only: male ρ .93, female .86; with reflectance-only: male ρ .41, female .81 -> reflectance matters much more for female faces.
