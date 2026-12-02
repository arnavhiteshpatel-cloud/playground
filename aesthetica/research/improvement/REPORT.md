# Improvement methods: evidence review for the Aesthetica recommendation engine

Team 10 (Recommendations & Knowledge Base). Written 2026-12-02, v1.0. Saved by the coordinator from Team 10's hand-back (the subagent could not write this file itself).
Deliverables: `registry/recommendations.yaml` (128 rules), `registry/observation_vocabulary.yaml` (120 keys), `research/improvement/sources.json` (148 sources, 113 peer-reviewed), `research/improvement/encyclopedia/` (18 articles). Citations in brackets are `sources.json` ids.

## 1. Scope and method
**Question.** Which appearance/presentation changes can the app suggest after analysing a consenting adult's photos, such that each rests on a specific observation, is safe, and is honestly labelled for evidence strength?
**Sources (2026-12-02):** Crossref (DOIs), PubMed E-utilities, OpenAlex, Semantic Scholar; organisational pages (AAD, FDA, WHO, ADA, AAO, ASPS, MHRA, RCSEd, CDC; optical and cost pages).
**Verification:** every peer-reviewed source matched to its DOI via Crossref; findings reported only when the abstract was read or an organisational page / several secondary sources confirmed it (exceptions noted in `notes`, e.g. Dixson & Brooks 2013, Neave & Shields 2008). Unread pages are not cited (a Cloudflare-blocked barbering textbook, AARP braces page, ASPS statistics PDFs, book records for P. Hurley and C. Jackson).
**Cost policy:** procedure prices only from pages fetched this session (ASPS cost pages — data year not stated; CareCredit/Synchrony 2026 cost study; Colgate orthodontic estimates). Everyday items use broad cost tiers (`basis: indicative_tier`). No rule promises a numeric rating change.
**Language policy:** observations describe what a photo shows ("reads as", "in your photos"), never anatomy as a defect. Where a rule touches an ordinary trait (high forehead, angular jaw, low upper-lid show, less projected chin) the rationale says it is ordinary variation and the change is optional.

## 2. Evidence classes
| Class | Label | Meaning | Example |
|---|---|---|---|
| 1 | Measurable | Objective optical/physical effect | 30 cm selfie enlarges the nose relative to face width [ward_2018] |
| 2 | Statistically supported | Controlled experiments, RCTs, meta-analyses | Daily sunscreen slowed skin ageing in an RCT [hughes_2013] |
| 3 | Subjective preference | Varies by person/culture/fashion | Grey vs dyed hair |
| 4 | Convention | Barber/stylist/optician/photographer/makeup practice, untested | Face-shape → haircut/frame matching [uky_face_shape_hair, henryford_frames] |
| 5 | Unsupported/contradicted/harmful | No evidence, contrary evidence, documented harm | Bone smashing, adult mewing remodelling, DNP |

Registry distribution: class 1: 23 · class 2: 36 · class 3: 3 · class 4: 53 · class 5 (warnings/myth-checks): 13. Most styling rules are class 4 and the UI must show that label.

## 3. Cross-cutting findings that shape the engine
1. **The photo often matters more than the face.** Within-person photo variability in attractiveness/trait judgements is comparable to or larger than between-person differences [jenkins_2011, todorov_porter_2014]; people choose worse profile photos of themselves than strangers do [white_2017]. Photography suggestions (distance, light, expression, angle, letting others choose) are cheapest, safest, best-evidenced and rank first for photo-presentation goals.
2. **Perspective is physics.** At ~30 cm the nasal base appears ~30% wider relative to the cheekbones than in an orthographic (very distant) projection, i.e. roughly 20% wider than at ~1.5 m (model estimate; the press release's "vs 5 ft" wording misstates the paper's baseline — see research/photography/formulas.md §2.3) [ward_2018, rutgers_2018_selfie]; close photos are judged less trustworthy and attractive [bryan_2012]. Feature measurements on close-range photos are biased (see `research/photography/formulas.md`).
3. **Grooming/cosmetic effects are real but modest relative to identity.** Makeup raises rated attractiveness [etcoff_2011, batres_robinson_2022] but the effect is small vs between-person differences [jones_kramer_2015, jones_kramer_2016]. Hence no numeric promises.
4. **Preferences shift.** Beard preferences depend on local prevalence [janif_2014]; brow ideals differ by viewer age [feser_2007]; smiling helps male attractiveness for long-term but not short-term judgements [okubo_2015]. Rules suggest experiments compared in standardised photos, not prescriptions.
5. **Safety and well-being first.** Looksmaxxing communities promote drastic/harmful practices [halpin_2025, grillo_2026_looksmaxxing, mekhail_2026, ganson_2026]; people with body-dysmorphic concerns rarely benefit from cosmetic procedures [bowyer_2016, crerand_2006]. Hence 13 harm-reduction cards, a well-being card that de-prioritises the improvement list when a user reports high distress, and no automated recommendation for procedures.

## 4. Domain reviews

### 4.1 Hairstyling and face shape
- **Practice:** stylists classify faces (oval, round, square, oblong, heart, diamond, triangle/pear) and "balance" toward an oval impression by moving visual volume [uky_face_shape_hair] — long faces: width or fringe, avoid height; round: height, close sides; pear: temple width; heart: fullness near jaw, side-swept fringe; diamond: width at forehead and chin. Barber vocabulary: textured crop, taper vs fade (no skin fade above the temples), take bulk out of the sides, leave length on top, curtain/side-swept fringe, guard numbers, blocked vs tapered neckline, point-cutting vs thinning shears.
- **Evidence:** face-shape matching = class 4 (no controlled study found). Class 2: hairstyle changes rated attractiveness of the same face; long/medium hair raised ratings of female faces mainly via perceived health [mesko_bereczkei_2004]; less scalp hair raises perceived age and lowers rated attractiveness of male faces [muscarella_cunningham_1996, wogalter_hosie_1991]; shaved head raised perceived dominance vs thinning hair [mannes_2013]; tight styles cause traction alopecia [aad_traction_alopecia].
- **Engine:** face-shape label is display-only; rules use continuous ratios (`face.length_to_width`, `face.forehead_to_cheek_width`, `face.jaw_to_cheek_width`, `forehead.visible_height`, `jaw.angle_prominence`); hair rules suppressed when the scalp is shaved/bare; every hair rule has a `what_to_tell_barber_or_stylist` script; jaw-softening/accentuating rules fire only on `pref.jawline_emphasis`.

### 4.2 Hairline presentation and hair loss (educational)
- Norwood (male) [norwood_1975] and Ludwig (female; diffuse crown thinning, frontal hairline preserved) [ludwig_1977]. Androgenetic alopecia affects up to 80% of Caucasian men and 42% of women and can reduce quality of life [kanti_2018, cash_1992].
- Treatments (educational, class 2): topical minoxidil (2%/5% men, 2% women), oral finasteride 1 mg (men), low-level laser superior to placebo in meta-analysis [adil_godwin_2017]; European S3 guideline [kanti_2018]; MHRA 2024 warns of psychiatric and sexual side effects of finasteride, possibly persistent, with patient alert card [mhra_finasteride_2024]. **No doses, no prescribing advice; dermatologist referral** (`edu.hair_loss_overview`).
- Presentation (classes 2/4): shorter textured cuts, matte products, buzz cut or shaved head (`hair.recession_*`, `hair.thinning_top_styling`); overhead light increases scalp visibility.
- Hair transplant (educational): US national average range USD 3,919–10,640 (CareCredit/Synchrony 2026, commercial source) [carecredit_hair_transplant_2026]; redistributes existing hair, does not stop ongoing loss.

### 4.3 Eyebrows
- **Practice:** brow mapping (start above inner canthus; tail on the line from nasal ala through outer canthus), tidying, pencil/powder filling, tinting, lamination, microblading.
- **Evidence (class 2):** brows are crucial for recognition — removing brows disrupted recognition more than removing eyes [sadr_2003]; brow/eye–skin contrast differs by sex and cosmetics adjust it [jones_russell_ward_2015, russell_2009]; facial contrast falls with age [porcheron_2013]; lowered, thick brows raise perceived dominance [keating_1985, witkower_tracy_2019]. Class 3: younger raters preferred lower brows peaking in the outer third; older raters preferred arched brows [feser_2007].
- **Safety:** FDA reports serious eye injuries including blindness from permanent lash/brow dyes; in the US only professional silver-nitrate products are permitted and coal-tar dyes must not be used on brows/lashes [fda_eye_cosmetics, fda_hair_dyes]. Microblading: infections, allergic/granulomatous reactions; fades over ~12–18 months [shishak_2025, suleman_2023].
- **Engine:** fill sparse areas, tint light brows (with safety notes), tidy strays, optional glabellar hair removal, check asymmetry in the photo before reshaping, extend the tail. Brow density is confounded by low brow–skin contrast, so `brows.contrast_with_skin` is measured separately.

### 4.4 Facial hair
- **Practice:** stubble lengths, boxed/short beard, goatee/anchor; neckline ~1–2 finger-widths above the Adam's apple; natural cheek line; shape matched to face (fuller sides for long faces, chin length for round); beards to make the jaw look more defined.
- **Evidence (class 2, mostly European-descent stimuli):** women rated heavy stubble most attractive; full beards highest for perceived parenting ability and health [dixson_brooks_2013, unsw_2013_stubble]; stubble most attractive, masculinity/dominance/age rose with facial hair [neave_shields_2008]; beards raised perceived age, status, aggressiveness but not attractiveness in NZ and Samoan samples [dixson_vasey_2012]; preferences depend on local prevalence [janif_2014] and vary across populations [dixson_2017_bigcity]; masculinity × beardedness interaction [dixson_2016_masculinity]; one small RCT of 3% minoxidil for beard growth [ingprasert_2016] — off-label/medical, educational only.
- **Class 4:** neckline placement, beard shaping; "beard sharpens the jawline" is a barber belief with no direct perception test — the rule calls it a styling effect, not a bone change. Razor-bump prevention per AAD [aad_razor_bumps].
- **Engine:** facial-hair rules require `pref.facial_hair_openness` (never assumed from sex presentation) and respect `user.cultural_grooming_constraints`; default suggestion is a reversible 2–3-week stubble experiment with standardised comparison photos.

### 4.5 Makeup
- **Evidence (class 2):** cosmetics increase eye/lip/brow–skin contrast, exaggerating a sex-differing contrast and restoring contrast lost with age [russell_2003, russell_2009, jones_russell_ward_2015, porcheron_2013]; makeup raised attractiveness, competence, likeability and trust at 250 ms; with longer viewing likeability/trust depended on the look [etcoff_2011] (industry co-authors); effect small vs identity even when professional [jones_kramer_2015, jones_kramer_2016]; makeup made women in their 40s–50s look younger and 20-year-olds older [russell_2019_makeup_age]; subtle professional makeup raised male attractiveness ratings (20 men, 200 raters) [batres_robinson_2022].
- **Class 4:** placement techniques (low upper-lid show, tightlining, under-eye colour correction).
- **Engine:** all makeup rules require `pref.makeup_interest` (curious/regular) for any sex presentation; age-aware rules use the user-reported age band, never an inferred one.

### 4.6 Skin appearance (educational; no diagnosis)
- **Sun protection (class 2):** RCT of 903 adults — daily broad-spectrum sunscreen showed no detectable increase in photoageing over 4.5 years and 24% less ageing than discretionary use (relative odds 0.76) [hughes_2013]; AAD recommends broad-spectrum SPF 30+ [aad_sunscreen]; twin data link sun exposure and smoking to looking older [guyuron_2009].
- **Retinoids (class 2):** strongest topical evidence for photoageing [mukherjee_2006]; 0.4% retinol improved fine wrinkling in an RCT on aged arm skin [kafi_2007].
- **Acne (class 2):** AAD guideline supports benzoyl peroxide and topical retinoids [reynolds_2024_acne]; adapalene 0.1% OTC in the US since 2016 [fda_differin_2016].
- **Perception (class 2):** skin colour evenness and condition affect perceived age, health, attractiveness [fink_2006, samson_2010, jones_2004_skin]; redness/yellowness affect perceived health [stephen_2009_perfusion]; more fruit and vegetables gave perceptibly healthier skin colour within 6 weeks (n=35) [whitehead_2012].
- **Class 4:** dry-skin routine [aad_dry_skin, purnamawati_2017]. **Hydration:** weak evidence that drinking water affects skin [akdeniz_2018, palma_2015] — treated as unsupported, not suggested. **Tanning:** sunless DHA tanners external use only; booth sprays and eye/lip exposure not approved [fda_sunless_tanners]; tanning beds IARC Group 1 carcinogen [el_ghissassi_2009, fda_tanning_beds].
- **Engine:** skin observations (spots, redness, tone evenness, shine, fine lines) are described as appearance in the photo; acne/redness/retinoid/pigmentation rules are `educational_only` with dermatologist referral; redness rules fire only under neutral white balance.

### 4.7 General grooming (class 4)
Trimming nose hair, lip balm, maintenance cuts, shave timing before photos, beard washing; supporting guidance on dry lips [aad_dry_skin], shaving technique [aad_razor_bumps], hair-dye patch tests [fda_hair_dyes].

### 4.8 Glasses and frames
- **Convention (class 4), "opposites attract":** round faces → angular frames wider than deep; oblong → deeper frames; square → round/oval; heart/diamond → rimless or cat-eye; oval → most styles [henryford_frames, allaboutvision_round] (no research support). Fit principles (frame width ≈ face width, pupils centred, top edge following brows) are convention but practical.
- **Evidence (class 2):** glasses draw gaze to the eyes; full-rim glasses can lower attractiveness while raising perceived intelligence and trustworthiness; rimless raised trustworthiness without an attractiveness penalty [leder_2011]; glasses associated with intellectualism [hellstrom_tekle_1994]; sunglasses lowered perceived trustworthiness [graham_ritchie_2019].
- **Class 1:** lens glare follows the mirror law; strong prescriptions minify/magnify the face behind the lens.
- **Engine:** fit rules rank above shape rules; for photos — fix glare, no sunglasses in the main profile photo.

### 4.9 Clothing and colour near the face (thin evidence)
- "Red makes you more attractive": original studies [elliot_niesta_2008, elliot_2010]; meta-analysis shows small, mixed, likely inflated effects (d = 0.26 men rating women, 0.13 women rating men; smaller in preregistered studies) [lehmann_2018]; three null replications (N=830) [peperkoorn_2016] → class 5/2.
- Seasonal/personal colour analysis: only an old, small controlled study with partial support [radeloff_1990] → class 3/5.
- Contrast/separation conventions (avoid clothing matching skin or background; avoid fine patterns causing moiré): classes 1 and 4.
- **Engine:** clothing rules are low priority and photo-focused; colour analysis offered as a free DIY fabric test.

### 4.10 Photographic technique
| Topic | Finding | Class | Sources |
|---|---|---|---|
| Camera distance | Close range enlarges central features; close photos rated less trustworthy/attractive | 1, 2 | ward_2018, bryan_2012, fried_2016 |
| Lighting direction | Lighting changes perceived 3D face shape; overhead light shadows the eyes | 1 | hill_bruce_1996, hunter_2015_light |
| Soft vs hard light | Larger sources → softer shadows, less texture | 1, 4 | hunter_2015_light |
| Colour cast | Skin-colour cues affect perceived health; casts distort them | 1, 2 | stephen_2009_perfusion, whitehead_2012 |
| Camera height/pitch | Vertical viewing angle changes perceived masculinity/femininity/attractiveness/dominance | 2 | burke_sulikowski_2010, sulikowski_2015, witkower_tracy_2019, mignault_2003 |
| Photo choice | Within-person variability is large; others choose better profile photos | 2 | jenkins_2011, todorov_porter_2014, white_2017 |
| Filters | Filtered selfies and appearance dissatisfaction (viewpoint) | 4 | rajanala_2018 |
| Analysis capture | Standardised frontal capture at 1.5–2 m, even light | 1 | research/photography |

### 4.11 Expression and gaze
Smiling raises rated attractiveness, sincerity and sociability, slightly lowering perceived independence and masculinity [reis_1990]; smile intensity can compensate for lower attractiveness [golle_2014]. Duchenne smiles rated more genuine, attractive, trustworthy (smaller difference in posed photos than video) [gunnery_ruben_2016, ekman_1990] and can be produced deliberately [krumhuber_manstead_2009]. Male faces: smiling helped long-term but not short-term attractiveness [okubo_2015]; pride most sexually attractive male expression [tracy_beall_2011] — so the rule offers both a smiling and a neutral shot. Direct gaze raises attractiveness, especially when smiling [ewing_2010, jones_2006_gaze, conway_2008]. The "squinch" photographer convention has no peer-reviewed test and no citable source → not encoded.

### 4.12 Posture and head angle in photos
Head tilted down with eyes on the lens increases perceived dominance via an illusion of lowered brows [witkower_tracy_2019]; downward-tilted female portraits preferred in 64–73% of pairs [sulikowski_2015]; head posture and gaze jointly affect dominance/anger judgements [toscano_2018, mignault_2003]; portraits favour the left cheek [nicholls_1999]. "Forehead forward and down" for the jaw–neck line is class-4 photographer convention, indirectly supported by pitch studies. "Power poses" did not change hormones in a large replication [ranehill_2015] — posture advice is purely visual.

### 4.13 Sleep, hydration, weight, smoking (general, conservative)
- Sleep (class 2): sleep-deprived faces rated less healthy, more tired, slightly less attractive [axelsson_2010]; cues: hanging eyelids, redder/swollen eyes, darker under-eyes, paler skin, droopy mouth corners [sundelin_2013]; less willingness to socialise [sundelin_2017]; adults need ≥7 h [watson_2015].
- Hydration: weak evidence for skin effects [akdeniz_2018, palma_2015]; not used.
- Weight: facial adiposity is a cue to perceived health [coetzee_2009, tinlin_2013]; "most attractive" can be thinner than "healthiest" [coetzee_2011]; attractiveness and leadership optima differ [re_perrett_2014]. **The app never estimates weight from the face and never triggers weight advice from photos.** Weight information only on explicit opt-in, with CDC's 1–2 lb (0.5–1 kg)/week guidance and clinician referral [cdc_losing_weight].
- Smoking: associated with older apparent age in twins [guyuron_2009]; educational card.

### 4.14 Dental and orthodontic topics (educational only)
Ideal smiles in digitally altered photos receive more positive social ratings [henson_2011, olsen_inglehart_2011]; whitened teeth more positive judgements [kershaw_2008]; lay people notice small irregularities much less than dentists [kokich_1999]. Whitening: in-office, dentist-supplied trays or OTC; temporary sensitivity in up to two-thirds early on; crowns/fillings don't whiten; consult a dentist [ada_whitening, carey_2014]; no prices given. Orthodontics: AAO gives no figures [aao_braces_cost]; Colgate's undated indicative ranges — braces ~USD 2,500–6,000, aligners ~3,500–8,000 [colgate_ortho_cost]. **Engine:** triggers only on a user-reported dental concern; the app never assesses teeth.

### 4.15 Dermatological, cosmetic and surgical procedures (educational only)
Cards appear only after explicit opt-in (`pref.interest_in_procedures: educational`) and a topic request. ASPS cost pages (fetched 2026-12-02; average surgeon fees, mostly excluding anaesthesia/OR; data year unstated):

| Procedure | ASPS average (USD) | Source id |
|---|---|---|
| Botulinum toxin | 435 | asps_cost_botulinum |
| Hyaluronic-acid filler | 715 | asps_cost_fillers |
| Non-HA filler | 901 | asps_cost_fillers |
| Lip filler | 743 | asps_cost_fillers |
| Chemical peel / laser resurfacing | 1,829 | asps_cost_chemical_peel, asps_cost_laser |
| Upper eyelid surgery | 3,359 | asps_cost_eyelid |
| Lower eyelid surgery | 3,876 | asps_cost_eyelid |
| Chin augmentation | 3,641 | asps_cost_chin |
| Rhinoplasty | 7,637 | asps_cost_rhinoplasty |
| Facelift | 11,395 | asps_cost_facelift |
| Hair transplant (US range, 2026) | 3,919–10,640 | carecredit_hair_transplant_2026 |

Risks: filler-related vision change — 98 literature cases, high-risk sites glabella and nose, most vision loss did not recover [beleznay_2015]; FDA warns against needle-free "hyaluron pens" and direct-to-consumer fillers [fda_needle_free_fillers_2021]; body-dysmorphic concerns predict poor satisfaction [bowyer_2016, crerand_2006]; clinicians raise ethical concerns about looksmaxxing-motivated patients [maini_janis_2026, moraga_2026, konig_2026]. Engine: the rhinoplasty card first asks the user to re-check their nose in photos taken at ≥1.5 m (selfie distortion [ward_2018]); the chin/jaw card first points to posture, lighting and beard shaping.

### 4.16 Harmful or unsupported community practices (class 5)
| Practice | Claim | Evidence and harm | Source ids | Rule |
|---|---|---|---|---|
| Bone smashing | Hitting the face remodels bone | No scientific basis; fractures and nerve injury warnings; search interest up ~5000% YoY | grillo_2024_bonesmashing, pacquelet_2024_bonesmashing, landers_parsh_2024, grillo_2026_looksmaxxing | warn.bone_smashing |
| Mewing/orthotropics for adult bone change | Tongue posture remodels the adult jaw | No evidence; RCSEd calls orthotropics "modern-day quackery"; GDC erased a prominent proponent (2024) | lee_2019_mewing, rcsed_orthotropics_2025, dentistry_mew_2024 | warn.mewing_bone_claims |
| Jaw trainers / facial exercise | Reshape the face | Systematic review found no controlled trials; one small uncontrolled pilot | van_borsel_2014, alam_2018 | warn.jaw_trainers_and_face_exercises |
| DNP | Rapid fat loss | Hyperthermia and death; 62 published deaths by 2011 | grundlingh_2011 | warn.dnp |
| Extreme dieting | Leaner face fast | Medical risks; attractiveness ideals can be thinner than health ideals | cdc_losing_weight, coetzee_2011 | warn.extreme_dieting |
| SARMs/anabolic steroids | Masculinise face/body | FDA: unapproved; liver injury, heart attack, stroke, infertility | fda_sarms_bodybuilding, vignali_2023, pope_2014 | warn.sarms_and_steroids |
| "Research" peptides (BPC-157, TB-500) | Healing/"glow" | Very-low-certainty human evidence (3 studies, n=30); contamination/dosing risks; regulatory flux | poolton_2026_bpc157, moiz_2026_peptides, fda_bpc157_compounding | warn.unregulated_peptides |
| Melanotan | Tan without sun | Unregulated; mole-change case reports | habbema_2017, sidhu_2026_melanotan | warn.melanotan |
| DIY fillers / needle-free pens | Cheap filler | FDA warning; vascular occlusion, blindness | fda_needle_free_fillers_2021, beleznay_2015 | warn.diy_injections_fillers |
| Unregulated skin-lightening products | Even tone | WHO: mercury-containing products hazardous | who_mercury_skin_2019 | warn.skin_bleaching_products |
| Tanning beds | "Healthy glow" | IARC Group 1; FDA warning | el_ghissassi_2009, fda_tanning_beds | warn.tanning_beds |
| Grey-market prescription drugs | DIY hair/skin/weight | Counterfeit risk; need monitoring | mhra_finasteride_2024, moiz_2026_peptides | warn.unsupervised_prescription_drugs |
| "Red clothing makes you attractive" | Wear red | Weak/contradicted (harmless myth) | lehmann_2018, peperkoorn_2016 | clothing.red_effect_reality_check |

A qualitative analysis of a large looksmaxxing forum documented harsh appraisal of men's faces, encouragement of drastic body alteration including limb lengthening and mewing, and "demoralisation" including encouragement of self-harm [halpin_2025]; clinician commentaries 2025–26 call for awareness [ganson_2026, mekhail_2026, konig_2026, moraga_2026, maini_janis_2026].

## 5. Design rules for the recommendation engine
1. **Personalised, not generic:** every rule has ≥1 observation or preference trigger beyond `sex_presentation`; rationales cite the observation and how many photos support it; rules never fire on `unknown`; anatomical-ratio keys only from quality-gated photos.
2. **Ranking:** `priority_hint`, then evidence class (2 > 1 > 4 > 3), then lower cost, lower effort, higher reversibility. Photo-presentation and sunscreen rules get the highest hints. Show 5–7 items at once.
3. **Categories never mix:** `educational_only` cards appear as "Learn more", never as suggested changes; procedure cards require explicit opt-in.
4. **Well-being override:** if `user.appearance_distress` is high — show `health.appearance_distress_support` first, hide procedure cards, limit to low-effort photo items.
5. **User control:** user-selected sex presentation with all styling options visible; cultural/religious constraints suppress conflicting rules; makeup and facial-hair rules opt-in.
6. **Wording:** "reads as", "in your photos", "optional"; never "flaw", "defect", "fix your …" or numeric promises; evidence-class badge on every suggestion.
7. **Re-measurement loop:** most rules end with "re-photograph under the same conditions and compare", using the standardised capture protocol.

## 6. Gaps, limitations, open questions
- Convention-heavy domains (haircut/frame/beard shape matching) have no controlled outcome studies; a within-person rating study would be valuable but is out of scope.
- Population coverage: mostly Western, European-descent faces and raters, often heterosexual mate-choice framings; grooming norms differ across cultures (stated in rule limitations).
- Measurement confounds: brow density, skin redness, under-eye darkness, scalp visibility and jaw definition depend strongly on lighting, white balance and pose → vocabulary marks them approximate; aggregate across photos and lower confidence when quality gates fail.
- Cost data: ASPS data year unstated; CareCredit and Colgate are commercial; everyday costs are tiers; refresh and localise before relying on them.
- Regulatory flux: BPC-157 status changed during 2026; re-check before shipping.
- Encyclopedia-only topics: prescription regimens, orthognathic surgery planning, limb lengthening, GLP-1 medicines.
- Threshold calibration: vocabulary cutpoints are heuristics or tertiles of a calibration set yet to be built; validation should calibrate them; never shown to users as norms.

## 7. File index
| File | Content |
|---|---|
| `registry/recommendations.yaml` | 128 rules across 13 domains; field reference in header |
| `registry/observation_vocabulary.yaml` | 120 keys: values, measurement recipe, measurability, notes |
| `research/improvement/sources.json` | 148 sources (113 peer-reviewed + regulatory/professional/cost pages) |
| `research/improvement/encyclopedia/*.md` | 18 offline articles with front matter and Sources |
| `research/improvement/PROGRESS.md` | Resumption log |
